from __future__ import annotations

from contextlib import contextmanager
from types import SimpleNamespace
from typing import Any

import pytest

from vocab_bot import db as db_module
from vocab_bot.db import SCHEMA_LOCK_KEY, Database


class FakeConnection:
    def __init__(self, log: list[Any], integer_columns: list[tuple[str, str]]) -> None:
        self.log = log
        self.integer_columns = integer_columns

    def execute(self, statement: Any, params: dict | None = None) -> SimpleNamespace:
        self.log.append(("execute", str(statement), params))
        rows = self.integer_columns if "information_schema.columns" in str(statement) else []
        return SimpleNamespace(all=lambda: rows)


class FakeEngine:
    def __init__(self, integer_columns: list[tuple[str, str]] | None = None) -> None:
        self.log: list[Any] = []
        self.integer_columns = integer_columns or []

    @contextmanager
    def begin(self):  # type: ignore[no-untyped-def]
        self.log.append("begin")
        yield FakeConnection(self.log, self.integer_columns)
        self.log.append("commit")


def _run_init(monkeypatch: pytest.MonkeyPatch, engine: FakeEngine) -> list[str]:
    database = Database.__new__(Database)
    database._engine = engine  # type: ignore[assignment]
    monkeypatch.setattr(db_module.Base.metadata, "create_all", lambda bind: engine.log.append(("create_all", bind)))
    database._init_sync()
    return [entry[1] for entry in engine.log if isinstance(entry, tuple) and entry[0] == "execute"]


def test_schema_setup_takes_the_advisory_lock_before_touching_tables(monkeypatch: pytest.MonkeyPatch) -> None:
    engine = FakeEngine()
    database = Database.__new__(Database)
    database._engine = engine  # type: ignore[assignment]
    monkeypatch.setattr(db_module.Base.metadata, "create_all", lambda bind: engine.log.append(("create_all", bind)))

    database._init_sync()

    assert engine.log[0] == "begin"
    _, sql, params = engine.log[1]
    assert "pg_advisory_xact_lock" in sql
    assert params == {"key": SCHEMA_LOCK_KEY}
    # Tables and column migrations all run on the locked connection, inside the one transaction.
    assert engine.log[2][0] == "create_all"
    assert isinstance(engine.log[2][1], FakeConnection)
    assert all(entry[0] == "execute" for entry in engine.log[3:-1])
    assert "ALTER TABLE" in engine.log[3][1]
    assert engine.log[-1] == "commit"


def test_narrow_telegram_id_columns_are_widened_to_bigint(monkeypatch: pytest.MonkeyPatch) -> None:
    # cards.id is INTEGER too, and must be left alone: only Telegram-id columns are widened.
    engine = FakeEngine([("users", "telegram_id"), ("cards", "user_id"), ("pending", "user_id"), ("cards", "id")])

    statements = _run_init(monkeypatch, engine)

    alters = [sql for sql in statements if "TYPE BIGINT" in sql]
    assert alters == [
        "ALTER TABLE users ALTER COLUMN telegram_id TYPE BIGINT",
        "ALTER TABLE cards ALTER COLUMN user_id TYPE BIGINT",
        "ALTER TABLE pending ALTER COLUMN user_id TYPE BIGINT",
    ]


def test_already_wide_columns_are_not_touched_again(monkeypatch: pytest.MonkeyPatch) -> None:
    statements = _run_init(monkeypatch, FakeEngine([("cards", "id")]))

    assert not [sql for sql in statements if "TYPE BIGINT" in sql]
