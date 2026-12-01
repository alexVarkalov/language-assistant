from __future__ import annotations

from unittest.mock import AsyncMock

import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient

from tests.helpers import make_user
from tests.webapi.conftest import auth_header
from vocab_bot.services import InvalidSubscription

FCM = "https://fcm.googleapis.com/fcm/send/one"
SUBSCRIPTION = {"endpoint": FCM, "expirationTime": None, "keys": {"p256dh": "p", "auth": "a"}}


@pytest.fixture
def push_app(app: FastAPI) -> FastAPI:
    app.state.user_service.record_seen.return_value = make_user(telegram_id=123)
    app.state.push_service = AsyncMock()
    return app


def _client(app: FastAPI) -> AsyncClient:
    return AsyncClient(transport=ASGITransport(app=app), base_url="http://test")


@pytest.mark.asyncio
async def test_subscribe_saves_the_browser_subscription(push_app: FastAPI) -> None:
    async with _client(push_app) as client:
        response = await client.put("/api/push/subscription", json=SUBSCRIPTION, headers=auth_header())

    assert response.status_code == 204
    push_app.state.push_service.subscribe.assert_awaited_once_with(user_id=123, endpoint=FCM, p256dh="p", auth="a")


@pytest.mark.asyncio
async def test_subscribe_rejects_a_foreign_endpoint(push_app: FastAPI) -> None:
    push_app.state.push_service.subscribe.side_effect = InvalidSubscription("nope")

    async with _client(push_app) as client:
        response = await client.put("/api/push/subscription", json=SUBSCRIPTION, headers=auth_header())

    assert response.status_code == 422
    assert response.json()["error"] == "invalid_subscription"


@pytest.mark.asyncio
async def test_subscribe_needs_the_keys(push_app: FastAPI) -> None:
    async with _client(push_app) as client:
        response = await client.put("/api/push/subscription", json={"endpoint": FCM}, headers=auth_header())

    assert response.status_code == 422
    push_app.state.push_service.subscribe.assert_not_awaited()


@pytest.mark.asyncio
async def test_unsubscribe(push_app: FastAPI) -> None:
    async with _client(push_app) as client:
        response = await client.request(
            "DELETE", "/api/push/subscription", json={"endpoint": FCM}, headers=auth_header()
        )

    assert response.status_code == 204
    push_app.state.push_service.unsubscribe.assert_awaited_once_with(user_id=123, endpoint=FCM)


@pytest.mark.asyncio
async def test_send_test_reports_how_many_devices_took_it(push_app: FastAPI) -> None:
    push_app.state.push_service.send_test.return_value = 2

    async with _client(push_app) as client:
        response = await client.post("/api/push/test", headers=auth_header())

    assert response.status_code == 200
    assert response.json() == {"delivered": 2}


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("method", "path", "body"),
    [
        ("PUT", "/api/push/subscription", SUBSCRIPTION),
        ("DELETE", "/api/push/subscription", {"endpoint": FCM}),
        ("POST", "/api/push/test", None),
    ],
)
async def test_push_routes_answer_404_without_a_vapid_key(app: FastAPI, method: str, path: str, body: object) -> None:
    app.state.user_service.record_seen.return_value = make_user(telegram_id=123)

    async with _client(app) as client:
        response = await client.request(method, path, json=body, headers=auth_header())

    assert response.status_code == 404
    assert response.json()["error"] == "push_disabled"


@pytest.mark.asyncio
async def test_push_routes_need_auth(push_app: FastAPI) -> None:
    async with _client(push_app) as client:
        response = await client.post("/api/push/test")

    assert response.status_code == 401
