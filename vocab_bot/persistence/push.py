from __future__ import annotations

import asyncio
from datetime import datetime

from sqlalchemy import delete, select
from sqlalchemy.dialects.postgresql import insert as pg_insert

from vocab_bot.persistence.models import PushSubscriptionRecord
from vocab_bot.persistence.types import PushSubscription


class PushStore:
    """Web Push subscriptions of the installed app, several per user (one per phone or browser)."""

    async def save_push_subscription(self, user_id: int, endpoint: str, p256dh: str, auth: str, now: datetime) -> None:
        await asyncio.to_thread(self._save_push_subscription_sync, user_id, endpoint, p256dh, auth, now)

    def _save_push_subscription_sync(self, user_id: int, endpoint: str, p256dh: str, auth: str, now: datetime) -> None:
        with self._session_factory() as session:
            stmt = pg_insert(PushSubscriptionRecord).values(
                endpoint=endpoint, user_id=user_id, p256dh=p256dh, auth=auth, created_at=now, updated_at=now
            )
            session.execute(
                stmt.on_conflict_do_update(
                    index_elements=["endpoint"],
                    set_={"user_id": user_id, "p256dh": p256dh, "auth": auth, "updated_at": now},
                )
            )
            session.commit()

    async def delete_push_subscription(self, endpoint: str, user_id: int | None = None) -> None:
        await asyncio.to_thread(self._delete_push_subscription_sync, endpoint, user_id)

    def _delete_push_subscription_sync(self, endpoint: str, user_id: int | None) -> None:
        """Only that user's row when `user_id` is given (a request from the app), else any (a dead endpoint)."""
        with self._session_factory() as session:
            stmt = delete(PushSubscriptionRecord).where(PushSubscriptionRecord.endpoint == endpoint)
            if user_id is not None:
                stmt = stmt.where(PushSubscriptionRecord.user_id == user_id)
            session.execute(stmt)
            session.commit()

    async def list_push_subscriptions(self, user_id: int) -> list[PushSubscription]:
        return await asyncio.to_thread(self._list_push_subscriptions_sync, user_id)

    def _list_push_subscriptions_sync(self, user_id: int) -> list[PushSubscription]:
        with self._session_factory() as session:
            rows = session.scalars(
                select(PushSubscriptionRecord)
                .where(PushSubscriptionRecord.user_id == user_id)
                .order_by(PushSubscriptionRecord.created_at)
            ).all()
            return [PushSubscription(endpoint=r.endpoint, p256dh=r.p256dh, auth=r.auth) for r in rows]
