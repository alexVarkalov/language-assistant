from __future__ import annotations

from dataclasses import replace
from datetime import UTC, datetime, timedelta

import fsrs
import pytest

from vocab_bot.persistence import Card
from vocab_bot.scheduling import (
    AGAIN,
    EASY,
    GOOD,
    HARD,
    QUALITIES,
    FsrsScheduler,
    Sm2Scheduler,
    difficulty_from_ease,
    to_fsrs_card,
)

NOW = datetime(2026, 12, 1, 9, 0, tzinfo=UTC)
TEN_MINUTES = timedelta(minutes=10)


def _card(**changes: object) -> Card:
    base = Card(
        id=1,
        user_id=7,
        source_text="кашель",
        target_text="der Husten",
        source_lang="RU",
        target_lang="DE",
        ease_factor=2.5,
        interval_days=0.0,
        repetition=0,
        next_review_at=NOW,
    )
    return replace(base, **changes)


def _days(when: datetime) -> float:
    return (when - NOW).total_seconds() / 86400


# --- SM-2 -------------------------------------------------------------------------------------------


def test_sm2_schedules_hard_like_good() -> None:
    scheduler = Sm2Scheduler(10)
    card = _card(repetition=3, interval_days=6.0)

    assert scheduler.review(card, HARD, NOW) == scheduler.review(card, GOOD, NOW)


def test_sm2_clears_fsrs_state_and_stamps_the_review() -> None:
    card = _card(repetition=3, interval_days=6.0, stability=9.0, difficulty=4.0, fsrs_state=2)

    schedule = Sm2Scheduler(10).review(card, GOOD, NOW)

    assert (schedule.stability, schedule.difficulty, schedule.fsrs_state, schedule.fsrs_step) == (None,) * 4
    assert schedule.last_reviewed_at == NOW


def test_sm2_preview_covers_every_grade() -> None:
    previews = Sm2Scheduler(10).preview(_card(), NOW)

    assert set(previews) == set(QUALITIES)
    assert previews[AGAIN] == NOW + TEN_MINUTES


# --- FSRS: new cards -------------------------------------------------------------------------------


def test_fsrs_new_card_previews() -> None:
    previews = FsrsScheduler().preview(_card(), NOW)

    # Again and Good keep a new word in the 10-minute learning steps; Easy skips them for days.
    assert previews[AGAIN] == NOW + TEN_MINUTES
    assert previews[GOOD] == NOW + TEN_MINUTES
    assert _days(previews[EASY]) >= 1


def test_fsrs_new_card_graduates_after_two_goods() -> None:
    scheduler = FsrsScheduler()
    first = scheduler.review(_card(), GOOD, NOW)
    assert first.fsrs_state == fsrs.State.Learning.value
    assert first.next_review_at == NOW + TEN_MINUTES

    learned = _card(
        repetition=first.repetition,
        next_review_at=first.next_review_at,
        stability=first.stability,
        difficulty=first.difficulty,
        fsrs_state=first.fsrs_state,
        fsrs_step=first.fsrs_step,
        last_reviewed_at=first.last_reviewed_at,
    )
    later = first.next_review_at
    second = scheduler.review(learned, GOOD, later)

    assert second.fsrs_state == fsrs.State.Review.value
    assert (second.next_review_at - later) >= timedelta(days=1)
    assert second.repetition == 2


def test_fsrs_review_counts_the_success_streak_and_keeps_ease() -> None:
    scheduler = FsrsScheduler()
    card = _card(repetition=4, interval_days=10.0, next_review_at=NOW, ease_factor=2.2)

    assert scheduler.review(card, GOOD, NOW).repetition == 5
    assert scheduler.review(card, HARD, NOW).repetition == 5
    failed = scheduler.review(card, AGAIN, NOW)
    assert failed.repetition == 0
    assert failed.ease_factor == 2.2
    assert failed.last_reviewed_at == NOW


# --- FSRS: cards arriving with SM-2 history ---------------------------------------------------------


def test_fsrs_converts_a_graduated_sm2_card() -> None:
    card = _card(repetition=5, interval_days=20.0, ease_factor=2.5, next_review_at=NOW)

    converted = to_fsrs_card(card, NOW)

    assert converted.state == fsrs.State.Review
    assert converted.stability == 20.0
    assert converted.difficulty == pytest.approx(5.0)
    assert converted.due == NOW
    assert converted.last_review == NOW - timedelta(days=20)


def test_fsrs_first_review_of_a_converted_card_respects_its_history() -> None:
    previews = FsrsScheduler().preview(_card(repetition=5, interval_days=20.0, next_review_at=NOW), NOW)

    # Remembered on time after 20 days: the gap grows, and the grades are ordered.
    assert _days(previews[AGAIN]) < 1
    assert 20 < _days(previews[HARD]) < _days(previews[GOOD]) < _days(previews[EASY])


def test_fsrs_treats_sm2_repetition_one_as_halfway_through_learning() -> None:
    converted = to_fsrs_card(_card(repetition=1, interval_days=10 / 1440), NOW)

    assert (converted.state, converted.step) == (fsrs.State.Learning, 1)
    assert _days(FsrsScheduler().preview(_card(repetition=1), NOW)[GOOD]) >= 1


def test_fsrs_prefers_its_own_state_over_sm2_fields() -> None:
    # SM-2 fields say "1 day"; FSRS's own stability says 20 days. FSRS's state wins.
    card = _card(
        repetition=6,
        interval_days=1.0,
        stability=20.0,
        difficulty=5.0,
        fsrs_state=fsrs.State.Review.value,
        last_reviewed_at=NOW - timedelta(days=20),
    )

    assert _days(FsrsScheduler().preview(card, NOW)[GOOD]) > 40


def test_fsrs_caps_the_interval() -> None:
    card = _card(
        repetition=20,
        stability=5000.0,
        difficulty=1.0,
        fsrs_state=fsrs.State.Review.value,
        last_reviewed_at=NOW - timedelta(days=300),
    )

    previews = FsrsScheduler(maximum_interval_days=365).preview(card, NOW)

    assert _days(previews[EASY]) <= 365


@pytest.mark.parametrize(("ease", "difficulty"), [(1.3, 9.0), (2.5, 5.0), (3.1, 3.0), (0.5, 10.0), (9.0, 1.0)])
def test_difficulty_from_ease(ease: float, difficulty: float) -> None:
    assert difficulty_from_ease(ease) == pytest.approx(difficulty)


def test_fsrs_learning_step_follows_the_short_interval() -> None:
    previews = FsrsScheduler(short_interval_minutes=3).preview(_card(), NOW)

    assert previews[AGAIN] == NOW + timedelta(minutes=3)
