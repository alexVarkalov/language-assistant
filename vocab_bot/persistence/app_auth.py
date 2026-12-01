from __future__ import annotations

import asyncio
from datetime import datetime

from sqlalchemy import delete, or_, update
from sqlalchemy.dialects.postgresql import insert as pg_insert

from vocab_bot.persistence.models import AppSessionRecord, LoginCodeRecord


class AppAuthStore:
    """Sign-in for the installed app: one-time login codes and the long-lived sessions they turn into."""

    async def replace_login_code(self, user_id: int, code_hash: str, now: datetime, expires_at: datetime) -> bool:
        return await asyncio.to_thread(self._replace_login_code_sync, user_id, code_hash, now, expires_at)

    def _replace_login_code_sync(self, user_id: int, code_hash: str, now: datetime, expires_at: datetime) -> bool:
        """False when another user holds the same code right now (the caller draws a new one)."""
        with self._session_factory() as session:
            session.execute(
                delete(LoginCodeRecord).where(
                    or_(LoginCodeRecord.user_id == user_id, LoginCodeRecord.expires_at <= now)
                )
            )
            stmt = (
                pg_insert(LoginCodeRecord)
                .values(code_hash=code_hash, user_id=user_id, created_at=now, expires_at=expires_at)
                .on_conflict_do_nothing(index_elements=["code_hash"])
                # Not `rowcount`: for an ORM-enabled INSERT psycopg reports -1, so it cannot tell a
                # skipped row from an inserted one. RETURNING yields a row only when one was inserted.
                .returning(LoginCodeRecord.code_hash)
            )
            inserted = session.execute(stmt).first() is not None
            session.commit()
            return inserted

    async def redeem_login_code(self, code_hash: str, now: datetime) -> int | None:
        return await asyncio.to_thread(self._redeem_login_code_sync, code_hash, now)

    def _redeem_login_code_sync(self, code_hash: str, now: datetime) -> int | None:
        """The code's user, deleting the code so it works once; None when unknown or expired."""
        with self._session_factory() as session:
            row = session.execute(
                delete(LoginCodeRecord)
                .where(LoginCodeRecord.code_hash == code_hash, LoginCodeRecord.expires_at > now)
                .returning(LoginCodeRecord.user_id)
            ).first()
            session.commit()
            return None if row is None else int(row.user_id)

    async def create_app_session(self, token_hash: str, user_id: int, now: datetime, expires_at: datetime) -> None:
        await asyncio.to_thread(self._create_app_session_sync, token_hash, user_id, now, expires_at)

    def _create_app_session_sync(self, token_hash: str, user_id: int, now: datetime, expires_at: datetime) -> None:
        with self._session_factory() as session:
            session.add(
                AppSessionRecord(
                    token_hash=token_hash, user_id=user_id, created_at=now, last_used_at=now, expires_at=expires_at
                )
            )
            session.commit()

    async def touch_app_session(self, token_hash: str, now: datetime, expires_at: datetime) -> int | None:
        return await asyncio.to_thread(self._touch_app_session_sync, token_hash, now, expires_at)

    def _touch_app_session_sync(self, token_hash: str, now: datetime, expires_at: datetime) -> int | None:
        """The session's user, extending it to `expires_at`; None when unknown or expired."""
        with self._session_factory() as session:
            row = session.execute(
                update(AppSessionRecord)
                .where(AppSessionRecord.token_hash == token_hash, AppSessionRecord.expires_at > now)
                .values(last_used_at=now, expires_at=expires_at)
                .returning(AppSessionRecord.user_id)
            ).first()
            session.commit()
            return None if row is None else int(row.user_id)

    async def delete_app_session(self, token_hash: str) -> None:
        await asyncio.to_thread(self._delete_app_session_sync, token_hash)

    def _delete_app_session_sync(self, token_hash: str) -> None:
        with self._session_factory() as session:
            session.execute(delete(AppSessionRecord).where(AppSessionRecord.token_hash == token_hash))
            session.commit()
