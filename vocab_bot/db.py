from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager

from sqlalchemy import create_engine, text
from sqlalchemy.engine import Connection, Engine
from sqlalchemy.orm import Session, sessionmaker

from vocab_bot.persistence import DEFAULT_REMINDERS_PER_DAY, BotUser, Card, PendingTranslation
from vocab_bot.persistence.app_auth import AppAuthStore
from vocab_bot.persistence.cards import CardStore
from vocab_bot.persistence.exercises import ExerciseStore
from vocab_bot.persistence.models import Base
from vocab_bot.persistence.pending import PendingStore
from vocab_bot.persistence.push import PushStore
from vocab_bot.persistence.users import UserStore

__all__ = ["BotUser", "Card", "Database", "PendingTranslation", "database_lifecycle"]

# Arbitrary, fixed id for the advisory lock that serialises schema setup across processes.
SCHEMA_LOCK_KEY = 0x766F6361  # "voca"

# Columns holding a Telegram user id. They were created as 32-bit INTEGER, which cannot store the ids of
# accounts registered in the last few years (> 2**31 - 1), so such users could not even be recorded.
TELEGRAM_ID_COLUMNS = (("users", "telegram_id"), ("cards", "user_id"), ("pending", "user_id"))


class Database(UserStore, PendingStore, CardStore, AppAuthStore, PushStore, ExerciseStore):
    """PostgreSQL persistence via SQLAlchemy ORM; public methods stay async."""

    def __init__(self, url: str) -> None:
        self._engine: Engine = create_engine(
            url,
            future=True,
        )
        self._session_factory = sessionmaker(bind=self._engine, expire_on_commit=False, class_=Session)

    async def init(self) -> None:
        await asyncio.to_thread(self._init_sync)

    def _init_sync(self) -> None:
        # The bot and the API start together and both run this. Without a lock, a new table makes them
        # race on CREATE TABLE and the loser dies with UniqueViolation on pg_type (seen 2026-11-30 when
        # review_logs was added). The transaction-scoped advisory lock queues the second process until
        # the first has committed; it then finds everything in place and changes nothing.
        with self._engine.begin() as conn:
            conn.execute(text("SELECT pg_advisory_xact_lock(:key)"), {"key": SCHEMA_LOCK_KEY})
            Base.metadata.create_all(conn)
            conn.execute(text("ALTER TABLE users ADD COLUMN IF NOT EXISTS preferred_locale VARCHAR"))
            conn.execute(text("ALTER TABLE users ADD COLUMN IF NOT EXISTS due_notified_at TIMESTAMP WITH TIME ZONE"))
            conn.execute(
                text(
                    "ALTER TABLE users ADD COLUMN IF NOT EXISTS reminders_per_day INTEGER NOT NULL "
                    f"DEFAULT {DEFAULT_REMINDERS_PER_DAY}"
                )
            )
            conn.execute(text("ALTER TABLE users ADD COLUMN IF NOT EXISTS daily_reminder_time VARCHAR(5)"))
            conn.execute(text("ALTER TABLE cards ADD COLUMN IF NOT EXISTS known_at TIMESTAMP WITH TIME ZONE"))
            for column, sql_type in (
                ("stability", "DOUBLE PRECISION"),
                ("difficulty", "DOUBLE PRECISION"),
                ("fsrs_state", "INTEGER"),
                ("fsrs_step", "INTEGER"),
                ("last_reviewed_at", "TIMESTAMP WITH TIME ZONE"),
            ):
                conn.execute(text(f"ALTER TABLE cards ADD COLUMN IF NOT EXISTS {column} {sql_type}"))
            # Wordbank details (2026-12); reversed by scripts/migrations/2026-12-01_card_details_down.sql.
            conn.execute(text("ALTER TABLE cards ADD COLUMN IF NOT EXISTS details JSONB"))
            conn.execute(text("ALTER TABLE cards ADD COLUMN IF NOT EXISTS source_ref VARCHAR"))
            _widen_telegram_id_columns(conn)


def _widen_telegram_id_columns(conn: Connection) -> None:
    """INTEGER -> BIGINT, only for columns still narrow: once done, a restart neither rewrites nor locks."""
    narrow = {
        (table, column)
        for table, column in conn.execute(
            text(
                "SELECT table_name, column_name FROM information_schema.columns "
                "WHERE table_schema = current_schema() AND data_type = 'integer'"
            )
        ).all()
    }
    for table, column in TELEGRAM_ID_COLUMNS:
        if (table, column) in narrow:
            conn.execute(text(f"ALTER TABLE {table} ALTER COLUMN {column} TYPE BIGINT"))


@asynccontextmanager
async def database_lifecycle(url: str):
    db = Database(url)
    await db.init()
    yield db
