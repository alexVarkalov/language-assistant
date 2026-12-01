from __future__ import annotations

from datetime import UTC, datetime
from types import SimpleNamespace

from sqlalchemy.dialects import postgresql

from tests.persistence.fakes import FakeSession, FakeSessionFactory
from vocab_bot.persistence import PushSubscription
from vocab_bot.persistence.push import PushStore

NOW = datetime(2026, 12, 2, 12, 0, tzinfo=UTC)
FCM = "https://fcm.googleapis.com/fcm/send/one"


class Store(PushStore):
    def __init__(self, session: FakeSession) -> None:
        self._session_factory = FakeSessionFactory(session)


def _sql(stmt: object) -> str:
    return str(stmt.compile(dialect=postgresql.dialect()))  # type: ignore[attr-defined]


def test_save_upserts_on_the_endpoint_so_a_device_can_change_accounts() -> None:
    session = FakeSession()

    Store(session)._save_push_subscription_sync(42, FCM, "p", "a", NOW)

    (stmt,) = session.executed
    sql = _sql(stmt)
    assert sql.startswith("INSERT INTO push_subscriptions")
    assert "ON CONFLICT (endpoint) DO UPDATE SET user_id = " in sql
    assert "created_at" not in sql.split("DO UPDATE")[1]
    assert session.committed == 1


def test_delete_from_the_app_is_limited_to_the_users_row() -> None:
    session = FakeSession()

    Store(session)._delete_push_subscription_sync(FCM, 42)

    sql = _sql(session.executed[0])
    assert "push_subscriptions.endpoint = " in sql and "push_subscriptions.user_id = " in sql


def test_delete_of_a_dead_endpoint_ignores_the_user() -> None:
    session = FakeSession()

    Store(session)._delete_push_subscription_sync(FCM, None)

    assert "user_id" not in _sql(session.executed[0])


def test_list_maps_rows_to_subscriptions() -> None:
    row = SimpleNamespace(endpoint=FCM, p256dh="p", auth="a")
    session = FakeSession(scalars_results=[[row]])

    assert Store(session)._list_push_subscriptions_sync(42) == [PushSubscription(FCM, "p", "a")]
