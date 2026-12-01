from __future__ import annotations

from datetime import datetime

from vocab_bot.db import Database
from vocab_bot.persistence import PushSubscription


class PushRepository:
    def __init__(self, db: Database) -> None:
        self._db = db

    async def save(self, *, user_id: int, endpoint: str, p256dh: str, auth: str, now: datetime) -> None:
        await self._db.save_push_subscription(user_id, endpoint, p256dh, auth, now)

    async def delete(self, *, endpoint: str, user_id: int | None = None) -> None:
        await self._db.delete_push_subscription(endpoint, user_id)

    async def list_for_user(self, user_id: int) -> list[PushSubscription]:
        return await self._db.list_push_subscriptions(user_id)
