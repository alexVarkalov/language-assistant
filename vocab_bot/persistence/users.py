from __future__ import annotations

import asyncio
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert

from vocab_bot.persistence.models import UserRecord
from vocab_bot.persistence.types import BotUser
from vocab_bot.persistence.utils import to_user, utc_now


class UserStore:
    async def upsert_user_seen(
        self,
        *,
        telegram_id: int,
        username: str | None,
        first_name: str | None,
        last_name: str | None,
        language_code: str | None,
    ) -> BotUser:
        return await asyncio.to_thread(
            self._upsert_user_seen_sync,
            telegram_id,
            username,
            first_name,
            last_name,
            language_code,
        )

    def _upsert_user_seen_sync(
        self,
        telegram_id: int,
        username: str | None,
        first_name: str | None,
        last_name: str | None,
        language_code: str | None,
    ) -> BotUser:
        now = utc_now()
        with self._session_factory() as session:
            stmt = pg_insert(UserRecord).values(
                telegram_id=telegram_id,
                username=username,
                first_name=first_name,
                last_name=last_name,
                language_code=language_code,
                is_allowed=False,
                created_at=now,
                updated_at=now,
                last_seen_at=now,
            )
            stmt = stmt.on_conflict_do_update(
                index_elements=["telegram_id"],
                set_={
                    "username": stmt.excluded.username,
                    "first_name": stmt.excluded.first_name,
                    "last_name": stmt.excluded.last_name,
                    "language_code": stmt.excluded.language_code,
                    "updated_at": now,
                    "last_seen_at": now,
                },
            )
            session.execute(stmt)
            record = session.scalar(select(UserRecord).where(UserRecord.telegram_id == telegram_id))
            session.commit()
            if record is None:
                msg = "failed to read user after upsert"
                raise RuntimeError(msg)
            return to_user(record)

    async def get_user(self, telegram_id: int) -> BotUser | None:
        return await asyncio.to_thread(self._get_user_sync, telegram_id)

    def _get_user_sync(self, telegram_id: int) -> BotUser | None:
        with self._session_factory() as session:
            record = session.scalar(select(UserRecord).where(UserRecord.telegram_id == telegram_id))
            return to_user(record) if record is not None else None

    async def set_user_allowed(self, telegram_id: int, allowed: bool) -> BotUser:
        return await asyncio.to_thread(self._set_user_allowed_sync, telegram_id, allowed)

    def _set_user_allowed_sync(self, telegram_id: int, allowed: bool) -> BotUser:
        now = utc_now()
        with self._session_factory() as session:
            record = session.scalar(select(UserRecord).where(UserRecord.telegram_id == telegram_id))
            if record is None:
                record = UserRecord(
                    telegram_id=telegram_id,
                    is_allowed=allowed,
                    created_at=now,
                    updated_at=now,
                    last_seen_at=now,
                )
                session.add(record)
            else:
                record.is_allowed = allowed
                record.updated_at = now
            session.commit()
            return to_user(record)

    async def set_user_timezone(self, telegram_id: int, timezone: str) -> BotUser:
        return await asyncio.to_thread(self._set_user_timezone_sync, telegram_id, timezone)

    def _set_user_timezone_sync(self, telegram_id: int, timezone: str) -> BotUser:
        now = utc_now()
        with self._session_factory() as session:
            record = session.scalar(select(UserRecord).where(UserRecord.telegram_id == telegram_id))
            if record is None:
                record = UserRecord(
                    telegram_id=telegram_id,
                    timezone=timezone,
                    is_allowed=False,
                    created_at=now,
                    updated_at=now,
                    last_seen_at=now,
                )
                session.add(record)
            else:
                record.timezone = timezone
                record.updated_at = now
            session.commit()
            return to_user(record)

    async def set_user_locale(self, telegram_id: int, locale: str) -> BotUser:
        return await asyncio.to_thread(self._set_user_locale_sync, telegram_id, locale)

    def _set_user_locale_sync(self, telegram_id: int, locale: str) -> BotUser:
        now = utc_now()
        with self._session_factory() as session:
            record = session.scalar(select(UserRecord).where(UserRecord.telegram_id == telegram_id))
            if record is None:
                record = UserRecord(
                    telegram_id=telegram_id,
                    preferred_locale=locale,
                    is_allowed=False,
                    created_at=now,
                    updated_at=now,
                    last_seen_at=now,
                )
                session.add(record)
            else:
                record.preferred_locale = locale
                record.updated_at = now
            session.commit()
            return to_user(record)

    async def set_user_reminders_per_day(self, telegram_id: int, reminders_per_day: int) -> BotUser:
        return await asyncio.to_thread(self._set_user_reminders_per_day_sync, telegram_id, reminders_per_day)

    def _set_user_reminders_per_day_sync(self, telegram_id: int, reminders_per_day: int) -> BotUser:
        now = utc_now()
        with self._session_factory() as session:
            record = session.scalar(select(UserRecord).where(UserRecord.telegram_id == telegram_id))
            if record is None:
                record = UserRecord(
                    telegram_id=telegram_id,
                    reminders_per_day=reminders_per_day,
                    is_allowed=False,
                    created_at=now,
                    updated_at=now,
                    last_seen_at=now,
                )
                session.add(record)
            else:
                record.reminders_per_day = reminders_per_day
                record.updated_at = now
            session.commit()
            return to_user(record)

    async def set_user_daily_reminder_time(self, telegram_id: int, daily_time: str) -> BotUser:
        return await asyncio.to_thread(self._set_user_daily_reminder_time_sync, telegram_id, daily_time)

    def _set_user_daily_reminder_time_sync(self, telegram_id: int, daily_time: str) -> BotUser:
        """Picking the time of the daily reminder also switches the user to one reminder a day."""
        now = utc_now()
        with self._session_factory() as session:
            record = session.scalar(select(UserRecord).where(UserRecord.telegram_id == telegram_id))
            if record is None:
                record = UserRecord(
                    telegram_id=telegram_id,
                    reminders_per_day=1,
                    daily_reminder_time=daily_time,
                    is_allowed=False,
                    created_at=now,
                    updated_at=now,
                    last_seen_at=now,
                )
                session.add(record)
            else:
                record.reminders_per_day = 1
                record.daily_reminder_time = daily_time
                record.updated_at = now
            session.commit()
            return to_user(record)

    async def list_users(self, limit: int = 50) -> list[BotUser]:
        return await asyncio.to_thread(self._list_users_sync, limit)

    def _list_users_sync(self, limit: int) -> list[BotUser]:
        with self._session_factory() as session:
            rows = session.scalars(select(UserRecord).order_by(UserRecord.last_seen_at.desc()).limit(limit)).all()
            return [to_user(record) for record in rows]

    async def set_due_notified_at(self, telegram_id: int, notified_at: datetime) -> None:
        await asyncio.to_thread(self._set_due_notified_at_sync, telegram_id, notified_at)

    def _set_due_notified_at_sync(self, telegram_id: int, notified_at: datetime) -> None:
        with self._session_factory() as session:
            record = session.scalar(select(UserRecord).where(UserRecord.telegram_id == telegram_id))
            if record is not None:
                record.due_notified_at = notified_at.astimezone(UTC).replace(microsecond=0)
            session.commit()
