from __future__ import annotations

from datetime import datetime

from vocab_bot.db import Database
from vocab_bot.persistence import BotUser


class UserRepository:
    def __init__(self, db: Database) -> None:
        self._db = db

    async def record_seen(
        self,
        *,
        telegram_id: int,
        username: str | None,
        first_name: str | None,
        last_name: str | None,
        language_code: str | None,
    ) -> BotUser:
        return await self._db.upsert_user_seen(
            telegram_id=telegram_id,
            username=username,
            first_name=first_name,
            last_name=last_name,
            language_code=language_code,
        )

    async def get(self, telegram_id: int) -> BotUser | None:
        return await self._db.get_user(telegram_id)

    async def set_allowed(self, telegram_id: int, allowed: bool) -> BotUser:
        return await self._db.set_user_allowed(telegram_id, allowed)

    async def set_timezone(self, telegram_id: int, timezone: str) -> BotUser:
        return await self._db.set_user_timezone(telegram_id, timezone)

    async def set_locale(self, telegram_id: int, locale: str) -> BotUser:
        return await self._db.set_user_locale(telegram_id, locale)

    async def set_reminders_per_day(self, telegram_id: int, reminders_per_day: int) -> BotUser:
        return await self._db.set_user_reminders_per_day(telegram_id, reminders_per_day)

    async def set_daily_reminder_time(self, telegram_id: int, daily_time: str) -> BotUser:
        return await self._db.set_user_daily_reminder_time(telegram_id, daily_time)

    async def list_recent(self, limit: int = 50) -> list[BotUser]:
        return await self._db.list_users(limit)

    async def set_due_notified_at(self, telegram_id: int, notified_at: datetime) -> None:
        await self._db.set_due_notified_at(telegram_id, notified_at)
