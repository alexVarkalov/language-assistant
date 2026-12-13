from __future__ import annotations

from datetime import datetime

from sqlalchemy import BigInteger, Boolean, DateTime, Float, Index, Integer, String, UniqueConstraint
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

from vocab_bot.persistence.types import DEFAULT_REMINDERS_PER_DAY


class Base(DeclarativeBase):
    pass


class UserRecord(Base):
    __tablename__ = "users"

    # Telegram user ids are 64-bit (accounts from the last few years are past 2**31), hence BIGINT.
    telegram_id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    username: Mapped[str | None] = mapped_column(String, nullable=True)
    first_name: Mapped[str | None] = mapped_column(String, nullable=True)
    last_name: Mapped[str | None] = mapped_column(String, nullable=True)
    language_code: Mapped[str | None] = mapped_column(String, nullable=True)
    preferred_locale: Mapped[str | None] = mapped_column(String, nullable=True)
    timezone: Mapped[str | None] = mapped_column(String, nullable=True)
    is_allowed: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    last_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    # When the last consolidated "N cards due" reminder was sent; NULL until the first one.
    due_notified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    # How many reminder slots a day the user opted into (1, 2 or 3; see services/notifications.py).
    reminders_per_day: Mapped[int] = mapped_column(Integer, nullable=False, default=DEFAULT_REMINDERS_PER_DAY)
    # Local "HH:MM" of the once-a-day reminder; NULL: the default time (only used with reminders_per_day = 1).
    daily_reminder_time: Mapped[str | None] = mapped_column(String(5), nullable=True)


class PendingRecord(Base):
    __tablename__ = "pending"

    id: Mapped[str] = mapped_column(String, primary_key=True)
    user_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    source_lang: Mapped[str] = mapped_column(String, nullable=False)
    target_lang: Mapped[str] = mapped_column(String, nullable=False)
    source_text: Mapped[str] = mapped_column(String, nullable=False)
    target_text: Mapped[str] = mapped_column(String, nullable=False)
    target_options: Mapped[str] = mapped_column(String, nullable=False, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class CardRecord(Base):
    __tablename__ = "cards"
    __table_args__ = (
        UniqueConstraint("user_id", "source_lang", "target_lang", "source_text"),
        Index("idx_cards_due", "user_id", "next_review_at", "awaiting_grade"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    source_lang: Mapped[str] = mapped_column(String, nullable=False)
    target_lang: Mapped[str] = mapped_column(String, nullable=False)
    source_text: Mapped[str] = mapped_column(String, nullable=False)
    target_text: Mapped[str] = mapped_column(String, nullable=False)
    ease_factor: Mapped[float] = mapped_column(Float, nullable=False, default=2.5)
    interval_days: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    repetition: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    next_review_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    # Legacy: set while a chat-based review was pending. Reviews now happen only in the Mini App; the column
    # stays (no destructive migrations) but is always False and no longer exposed on `Card`.
    awaiting_grade: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    # Set when the user says they already know the word ("I know it" in the Mini App): the card is kept,
    # so saving the word again cannot bring it back, but it never comes up for review. NULL = learning.
    known_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    # FSRS memory state, see `Card` / vocab_bot/scheduling.py. NULL until the first FSRS review.
    stability: Mapped[float | None] = mapped_column(Float, nullable=True)
    difficulty: Mapped[float | None] = mapped_column(Float, nullable=True)
    fsrs_state: Mapped[int | None] = mapped_column(Integer, nullable=True)
    fsrs_step: Mapped[int | None] = mapped_column(Integer, nullable=True)
    last_reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    # What the card's back shows besides the translation (grammar, an example and its translation), from
    # a wordbank that has it, and which wordbank entry it came from ("goethe:Apfel"). NULL for cards saved
    # from the chat. Neither takes part in scheduling. Down-migration: scripts/migrations/.
    details: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    source_ref: Mapped[str | None] = mapped_column(String, nullable=True)


class ReviewLogRecord(Base):
    """
    One row per graded review, written in the same transaction as the card's new schedule.

    Nothing reads it yet: it is the review history a future FSRS scheduler needs to fit its weights to
    real recall. It records the card as it was when shown — how
    overdue it was, its schedule — and what the grade turned that into, so the history is replayable
    under any scheduler. Rows are append-only; there is no foreign key (cards are never deleted).
    """

    __tablename__ = "review_logs"
    __table_args__ = (
        Index("idx_review_logs_user_time", "user_id", "reviewed_at"),
        Index("idx_review_logs_card", "card_id"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    card_id: Mapped[int] = mapped_column(Integer, nullable=False)
    user_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    # The grade as the app sent it: 0 Again, 3 Good, 5 Easy (SM-2 scale).
    quality: Mapped[int] = mapped_column(Integer, nullable=False)
    reviewed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    # The card before the review: when it was due, and its SM-2 state.
    due_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    ease_factor_before: Mapped[float] = mapped_column(Float, nullable=False)
    interval_days_before: Mapped[float] = mapped_column(Float, nullable=False)
    repetition_before: Mapped[int] = mapped_column(Integer, nullable=False)
    # What the review scheduled.
    interval_days_after: Mapped[float] = mapped_column(Float, nullable=False)
    next_review_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class LoginCodeRecord(Base):
    """
    A one-time code the bot sent for signing in to the installed app (/login). Only its hash is stored;
    redeeming deletes the row, and issuing a new code for the user deletes the old one.
    """

    __tablename__ = "login_codes"
    __table_args__ = (Index("idx_login_codes_user", "user_id"),)

    code_hash: Mapped[str] = mapped_column(String, primary_key=True)
    user_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class AppSessionRecord(Base):
    """
    A signed-in installed app (outside Telegram): the bearer token's hash and whose it is. Each use moves
    `expires_at` forward, so a phone that opens the app now and then stays signed in.
    """

    __tablename__ = "app_sessions"
    __table_args__ = (Index("idx_app_sessions_user", "user_id"),)

    token_hash: Mapped[str] = mapped_column(String, primary_key=True)
    user_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    last_used_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class PushSubscriptionRecord(Base):
    """
    A browser subscribed to the installed app's notifications. The endpoint is the key: signing in to
    another account on the same phone moves the subscription to that account.
    """

    __tablename__ = "push_subscriptions"
    __table_args__ = (Index("idx_push_subscriptions_user", "user_id"),)

    endpoint: Mapped[str] = mapped_column(String, primary_key=True)
    user_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    p256dh: Mapped[str] = mapped_column(String, nullable=False)
    auth: Mapped[str] = mapped_column(String, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class ExerciseRunRecord(Base):
    """
    One go at a grammar test (vocab_bot/exercises.py). The exercises themselves are files, not rows:
    `exercise_id` is the file name, so there is no foreign key. `score` (gaps right within the allowed
    tries) is set when the last gap is settled; a run left half-done keeps `finished_at` NULL.
    """

    __tablename__ = "exercise_runs"
    __table_args__ = (Index("idx_exercise_runs_user", "user_id", "exercise_id"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    exercise_id: Mapped[str] = mapped_column(String, nullable=False)
    gap_count: Mapped[int] = mapped_column(Integer, nullable=False)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    score: Mapped[int | None] = mapped_column(Integer, nullable=True)


class ExerciseAnswerRecord(Base):
    """Every answer typed in a run, right or wrong: the tries per gap are counted from these rows."""

    __tablename__ = "exercise_answers"
    __table_args__ = (Index("idx_exercise_answers_run", "run_id"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    run_id: Mapped[int] = mapped_column(Integer, nullable=False)
    gap_index: Mapped[int] = mapped_column(Integer, nullable=False)
    answer: Mapped[str] = mapped_column(String, nullable=False)
    correct: Mapped[bool] = mapped_column(Boolean, nullable=False)
    answered_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
