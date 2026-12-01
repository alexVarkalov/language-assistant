from __future__ import annotations

from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

from sqlalchemy.dialects import postgresql

from tests.persistence.fakes import FakeSession, FakeSessionFactory
from vocab_bot.persistence.app_auth import AppAuthStore
from vocab_bot.persistence.models import AppSessionRecord

NOW = datetime(2026, 12, 1, 12, 0, tzinfo=UTC)
LATER = NOW + timedelta(minutes=10)


class Store(AppAuthStore):
    def __init__(self, session: FakeSession) -> None:
        self._session_factory = FakeSessionFactory(session)


def _sql(stmt: object) -> str:
    return str(stmt.compile(dialect=postgresql.dialect()))  # type: ignore[attr-defined]


def test_replace_login_code_drops_the_users_old_and_all_expired_codes_first() -> None:
    session = FakeSession()

    assert Store(session)._replace_login_code_sync(42, "h", NOW, LATER) is True

    cleanup, insert = session.executed
    assert _sql(cleanup).startswith("DELETE FROM login_codes WHERE login_codes.user_id = ")
    assert "login_codes.expires_at <= " in _sql(cleanup)
    assert "ON CONFLICT (code_hash) DO NOTHING RETURNING login_codes.code_hash" in _sql(insert)
    assert session.committed == 1


def test_replace_login_code_reports_a_taken_code() -> None:
    # No RETURNING row = the insert was skipped. (rowcount is no help: psycopg says -1 either way.)
    session = FakeSession(execute_rowcount=-1)
    session.execute_first = None

    assert Store(session)._replace_login_code_sync(42, "h", NOW, LATER) is False


def test_redeem_login_code_deletes_the_live_code_and_returns_its_user() -> None:
    session = FakeSession(execute_first=SimpleNamespace(user_id=42))

    assert Store(session)._redeem_login_code_sync("h", NOW) == 42
    sql = _sql(session.executed[0])
    assert sql.startswith("DELETE FROM login_codes")
    assert "login_codes.expires_at > " in sql
    assert "RETURNING login_codes.user_id" in sql


def test_redeem_unknown_code_is_none() -> None:
    session = FakeSession(execute_rowcount=0)

    assert Store(session)._redeem_login_code_sync("h", NOW) is None


def test_create_app_session_adds_a_row() -> None:
    session = FakeSession()

    Store(session)._create_app_session_sync("th", 42, NOW, LATER)

    (record,) = session.added
    assert isinstance(record, AppSessionRecord)
    assert (record.token_hash, record.user_id, record.last_used_at, record.expires_at) == ("th", 42, NOW, LATER)
    assert session.committed == 1


def test_touch_app_session_extends_a_live_session() -> None:
    session = FakeSession(execute_first=SimpleNamespace(user_id=42))

    assert Store(session)._touch_app_session_sync("th", NOW, LATER) == 42
    sql = _sql(session.executed[0])
    assert sql.startswith("UPDATE app_sessions SET last_used_at=")
    assert "app_sessions.expires_at > " in sql


def test_touch_unknown_session_is_none() -> None:
    session = FakeSession(execute_rowcount=0)

    assert Store(session)._touch_app_session_sync("th", NOW, LATER) is None


def test_delete_app_session() -> None:
    session = FakeSession()

    Store(session)._delete_app_session_sync("th")

    assert _sql(session.executed[0]).startswith("DELETE FROM app_sessions WHERE app_sessions.token_hash = ")
    assert session.committed == 1
