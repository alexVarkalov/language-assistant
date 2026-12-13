from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

# How many "cards to review" reminders a user gets per day at most; the slot times live in services.
REMINDER_OPTIONS: tuple[int, ...] = (1, 2, 3)
DEFAULT_REMINDERS_PER_DAY = 1
# The once-a-day reminder's local time when the user has not picked one ("HH:MM").
DEFAULT_DAILY_REMINDER_TIME = "09:00"


@dataclass(frozen=True)
class PendingTranslation:
    id: str
    user_id: int
    source_lang: str
    target_lang: str
    source_text: str
    target_text: str
    target_options: tuple[str, ...]


@dataclass(frozen=True)
class Card:
    id: int
    user_id: int
    source_text: str
    target_text: str
    source_lang: str
    target_lang: str
    ease_factor: float
    interval_days: float
    repetition: int
    next_review_at: datetime
    # FSRS memory state (vocab_bot/scheduling.py); all None until the card is first reviewed under FSRS,
    # and cleared again by an SM-2 review, so they are only ever what FSRS itself last wrote.
    stability: float | None = None
    difficulty: float | None = None
    fsrs_state: int | None = None  # fsrs.State: 1 learning, 2 review, 3 relearning
    fsrs_step: int | None = None  # index into the learning/relearning steps while in one
    last_reviewed_at: datetime | None = None
    # From a wordbank entry with details ({"grammar": ..., "example": ..., ...}, see vocab_bot/wordbank.py
    # WordDetails); None for chat-saved cards. `source_ref` names the entry: "goethe:Apfel".
    details: dict[str, str] | None = None
    source_ref: str | None = None


@dataclass(frozen=True)
class CardSchedule:
    """Everything a graded review writes back to a card. Produced by a scheduler, stored as one update."""

    next_review_at: datetime
    ease_factor: float
    interval_days: float
    repetition: int
    last_reviewed_at: datetime
    stability: float | None = None
    difficulty: float | None = None
    fsrs_state: int | None = None
    fsrs_step: int | None = None


@dataclass(frozen=True)
class BotUser:
    telegram_id: int
    username: str | None
    first_name: str | None
    last_name: str | None
    language_code: str | None
    preferred_locale: str | None
    timezone: str | None
    is_allowed: bool
    created_at: datetime
    updated_at: datetime
    last_seen_at: datetime
    due_notified_at: datetime | None = None
    reminders_per_day: int = DEFAULT_REMINDERS_PER_DAY
    daily_reminder_time: str | None = None  # "HH:MM" for the once-a-day reminder; None: the default


@dataclass(frozen=True)
class PushSubscription:
    """A browser's Web Push subscription (the installed app's notifications): where to POST and its keys."""

    endpoint: str
    p256dh: str
    auth: str


@dataclass(frozen=True)
class ExerciseAnswer:
    """One answer typed in a grammar-test run."""

    gap_index: int
    answer: str
    correct: bool


@dataclass(frozen=True)
class ExerciseRun:
    """One go at a grammar test, with every answer typed so far (oldest first)."""

    id: int
    user_id: int
    exercise_id: str
    gap_count: int
    started_at: datetime
    finished_at: datetime | None
    score: int | None
    answers: tuple[ExerciseAnswer, ...] = ()
