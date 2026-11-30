"""
The two review schedulers, behind one interface: SM-2 (the original, `vocab_bot/srs.py`) and FSRS.

A deployment picks one with `SCHEDULER` (see `Settings`). Both turn "this card, this grade, now" into a
`CardSchedule` the store writes back, and both can preview where each grade would send a card, which the
Mini App shows on its buttons. Pure: no I/O, no clock — `now` is always passed in.

Grades travel as the app's `quality` numbers, on the SM-2 scale it has always used: 0 Again, 2 Hard,
3 Good, 5 Easy. Hard is new with FSRS; SM-2 has no "correct but hard" step below Good that keeps a
card's progress, so under SM-2 it is scheduled exactly like Good.

FSRS state is converted lazily. A card that has never been reviewed under FSRS (its `fsrs_state` is
None) is mapped from its SM-2 fields on the spot, so switching a deployment over needs no migration,
and an SM-2 review clears the FSRS fields so switching back and forth never reads stale state.
"""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Protocol

import fsrs

from vocab_bot.persistence import Card, CardSchedule
from vocab_bot.srs import SrsState, next_review_datetime

AGAIN, HARD, GOOD, EASY = 0, 2, 3, 5
QUALITIES: tuple[int, ...] = (AGAIN, HARD, GOOD, EASY)

FSRS_RATINGS = {AGAIN: fsrs.Rating.Again, HARD: fsrs.Rating.Hard, GOOD: fsrs.Rating.Good, EASY: fsrs.Rating.Easy}

# SM-2 ease factor (1.3 hard … 2.5 default … ~3 easy) → FSRS difficulty (10 hard … 1 easy), for the
# one-off mapping of a card that arrives at FSRS with SM-2 history. Linear: 1.3 → 9, 2.5 → 5, 3.1 → 3.
SM2_MIN_EASE = 1.3
DIFFICULTY_AT_MIN_EASE = 9.0
DIFFICULTY_PER_EASE = 10.0 / 3.0
MIN_CONVERTED_STABILITY_DAYS = 1.0


class Scheduler(Protocol):
    # What the scheduler was built from, comparable: the bot and the API each build one from Settings
    # and must agree (tests/test_main_post_init.py).
    config: tuple[object, ...]

    def review(self, card: Card, quality: int, now: datetime) -> CardSchedule: ...

    def preview(self, card: Card, now: datetime) -> dict[int, datetime]: ...


class Sm2Scheduler:
    """The original scheduler. Hard is scheduled like Good (see the module docstring)."""

    def __init__(self, short_interval_minutes: int = 10) -> None:
        self._short_interval_minutes = max(1, short_interval_minutes)
        self.config = ("sm2", self._short_interval_minutes)

    def review(self, card: Card, quality: int, now: datetime) -> CardSchedule:
        before = SrsState(card.ease_factor, card.interval_days, card.repetition)
        sm2_quality = GOOD if quality == HARD else quality
        when, after = next_review_datetime(before, sm2_quality, now, self._short_interval_minutes)
        return CardSchedule(
            next_review_at=when,
            ease_factor=after.ease_factor,
            interval_days=after.interval_days,
            repetition=after.repetition,
            last_reviewed_at=now,
        )

    def preview(self, card: Card, now: datetime) -> dict[int, datetime]:
        return {quality: self.review(card, quality, now).next_review_at for quality in QUALITIES}


class FsrsScheduler:
    def __init__(
        self,
        *,
        desired_retention: float = 0.9,
        parameters: tuple[float, ...] | None = None,
        short_interval_minutes: int = 10,
        maximum_interval_days: int = 365,
    ) -> None:
        step = timedelta(minutes=max(1, short_interval_minutes))
        self.config = ("fsrs", desired_retention, parameters, step, maximum_interval_days)
        options = {
            "desired_retention": desired_retention,
            # Two short steps: Again or Good on a new card bring it back in `step` (as SM-2 did), a second
            # Good graduates it; Easy graduates at once, straight to days.
            "learning_steps": (step, step),
            "relearning_steps": (step,),
            "maximum_interval": maximum_interval_days,
        }
        if parameters is not None:
            options["parameters"] = parameters
        # Fuzzing spreads cards added together (a whole wordbank topic) over neighbouring days. Previews
        # use an unfuzzed twin so the buttons show the stable value instead of a different dice roll each time.
        self._scheduler = fsrs.Scheduler(**options, enable_fuzzing=True)
        self._preview_scheduler = fsrs.Scheduler(**options, enable_fuzzing=False)

    def review(self, card: Card, quality: int, now: datetime) -> CardSchedule:
        return self._review_with(self._scheduler, card, quality, now)

    def preview(self, card: Card, now: datetime) -> dict[int, datetime]:
        return {
            quality: self._review_with(self._preview_scheduler, card, quality, now).next_review_at
            for quality in QUALITIES
        }

    def _review_with(self, scheduler: fsrs.Scheduler, card: Card, quality: int, now: datetime) -> CardSchedule:
        updated, _ = scheduler.review_card(to_fsrs_card(card, now), FSRS_RATINGS[quality], now)
        return CardSchedule(
            next_review_at=updated.due,
            ease_factor=card.ease_factor,  # SM-2 only; kept so switching back to SM-2 has something sane
            interval_days=max(0.0, (updated.due - now).total_seconds() / 86400),
            # Success streak, as SM-2 counted it: review direction is staged on it (services/reviews.py).
            repetition=0 if quality == AGAIN else card.repetition + 1,
            last_reviewed_at=now,
            stability=updated.stability,
            difficulty=updated.difficulty,
            fsrs_state=updated.state.value,
            fsrs_step=updated.step,
        )


def to_fsrs_card(card: Card, now: datetime) -> fsrs.Card:
    """The card as FSRS sees it: its stored FSRS state, or one derived from its SM-2 history."""
    if card.fsrs_state is not None:
        return fsrs.Card(
            card_id=card.id,
            state=fsrs.State(card.fsrs_state),
            step=card.fsrs_step,
            stability=card.stability,
            difficulty=card.difficulty,
            due=card.next_review_at,
            last_review=card.last_reviewed_at,
        )
    if card.repetition == 0:
        return fsrs.Card(card_id=card.id, state=fsrs.State.Learning, step=0, due=card.next_review_at)
    if card.repetition == 1:
        # SM-2's first Good was a 10-minute step, i.e. the first learning step done.
        return fsrs.Card(card_id=card.id, state=fsrs.State.Learning, step=1, due=card.next_review_at)
    # A graduated card: SM-2's interval is how long it was expected to be remembered, which is what FSRS
    # stability means (days until recall drops to 90%).
    interval = max(card.interval_days, MIN_CONVERTED_STABILITY_DAYS)
    last_review = min(card.next_review_at - timedelta(days=interval), now)
    return fsrs.Card(
        card_id=card.id,
        state=fsrs.State.Review,
        stability=interval,
        difficulty=difficulty_from_ease(card.ease_factor),
        due=card.next_review_at,
        last_review=last_review,
    )


def difficulty_from_ease(ease_factor: float) -> float:
    difficulty = DIFFICULTY_AT_MIN_EASE - (ease_factor - SM2_MIN_EASE) * DIFFICULTY_PER_EASE
    return min(10.0, max(1.0, difficulty))
