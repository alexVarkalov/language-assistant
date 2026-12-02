from __future__ import annotations

from datetime import UTC, datetime

from vocab_bot.persistence.models import CardRecord, UserRecord
from vocab_bot.persistence.types import DEFAULT_REMINDERS_PER_DAY, BotUser, Card


def utc_now() -> datetime:
    return datetime.now(tz=UTC)


def to_card(record: CardRecord) -> Card:
    return Card(
        id=record.id,
        user_id=record.user_id,
        source_text=record.source_text,
        target_text=record.target_text,
        source_lang=record.source_lang,
        target_lang=record.target_lang,
        ease_factor=record.ease_factor,
        interval_days=record.interval_days,
        repetition=record.repetition,
        next_review_at=record.next_review_at,
        stability=record.stability,
        difficulty=record.difficulty,
        fsrs_state=record.fsrs_state,
        fsrs_step=record.fsrs_step,
        last_reviewed_at=record.last_reviewed_at,
        details=record.details or None,
        source_ref=record.source_ref,
    )


def to_user(record: UserRecord) -> BotUser:
    return BotUser(
        telegram_id=record.telegram_id,
        username=record.username,
        first_name=record.first_name,
        last_name=record.last_name,
        language_code=record.language_code,
        preferred_locale=record.preferred_locale,
        timezone=record.timezone,
        is_allowed=bool(record.is_allowed),
        created_at=record.created_at,
        updated_at=record.updated_at,
        last_seen_at=record.last_seen_at,
        due_notified_at=record.due_notified_at,
        reminders_per_day=(
            DEFAULT_REMINDERS_PER_DAY if record.reminders_per_day is None else int(record.reminders_per_day)
        ),
        daily_reminder_time=record.daily_reminder_time,
    )
