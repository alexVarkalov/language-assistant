from __future__ import annotations

from datetime import datetime

from vocab_bot.db import Database


class AppAuthRepository:
    def __init__(self, db: Database) -> None:
        self._db = db

    async def replace_login_code(self, *, user_id: int, code_hash: str, now: datetime, expires_at: datetime) -> bool:
        return await self._db.replace_login_code(user_id, code_hash, now, expires_at)

    async def redeem_login_code(self, *, code_hash: str, now: datetime) -> int | None:
        return await self._db.redeem_login_code(code_hash, now)

    async def create_session(self, *, token_hash: str, user_id: int, now: datetime, expires_at: datetime) -> None:
        await self._db.create_app_session(token_hash, user_id, now, expires_at)

    async def touch_session(self, *, token_hash: str, now: datetime, expires_at: datetime) -> int | None:
        return await self._db.touch_app_session(token_hash, now, expires_at)

    async def delete_session(self, *, token_hash: str) -> None:
        await self._db.delete_app_session(token_hash)
