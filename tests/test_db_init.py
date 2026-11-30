from __future__ import annotations

from contextlib import contextmanager
from typing import Any

import pytest

from vocab_bot import db as db_module
from vocab_bot.db import SCHEMA_LOCK_KEY, Database


class FakeConnection:
    def __init__(self, log: list[Any]) -> None:
        self.log = log

    def execute(self, statement: Any, params: dict | None = None) -> None:
        self.log.append(("execute", str(statement), params))


class FakeEngine:
    def __init__(self) -> None:
        self.log: list[Any] = []

    @contextmanager
    def begin(self):  # type: ignore[no-untyped-def]
        self.log.append("begin")
        yield FakeConnection(self.log)
        self.log.append("commit")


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
