from __future__ import annotations

import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient

from tests.helpers import make_user
from tests.webapi.conftest import auth_header


def _client(app: FastAPI) -> AsyncClient:
    return AsyncClient(transport=ASGITransport(app=app), base_url="http://test")


@pytest.fixture
def authed_app(app: FastAPI) -> FastAPI:
    app.state.user_service.record_seen.return_value = make_user(
        telegram_id=123, preferred_locale="ru", timezone=None, reminders_per_day=2
    )
    return app


@pytest.mark.asyncio
async def test_get_settings(authed_app: FastAPI) -> None:
    async with _client(authed_app) as client:
        response = await client.get("/api/settings", headers=auth_header())

    assert response.status_code == 200
    assert response.json() == {
        "locale": "ru",
        "locales": ["en", "ru"],
        "timezone": None,
        "reminders_per_day": 2,
        "daily_reminder_time": "09:00",
        "reminder_options": [
            {"value": 1, "times": ["09:00"]},
            {"value": 2, "times": ["09:00", "19:00"]},
            {"value": 3, "times": ["09:00", "14:00", "19:00"]},
        ],
    }


@pytest.mark.asyncio
async def test_put_settings_changes_only_the_fields_sent(authed_app: FastAPI) -> None:
    service = authed_app.state.user_service
    service.set_timezone.return_value = make_user(timezone="Europe/Berlin", reminders_per_day=2)
    service.set_reminders_per_day.return_value = make_user(
        timezone="Europe/Berlin", preferred_locale="ru", reminders_per_day=3
    )

    async with _client(authed_app) as client:
        response = await client.put(
            "/api/settings", headers=auth_header(), json={"timezone": "Europe/Berlin", "reminders_per_day": 3}
        )

    assert response.status_code == 200
    assert response.json()["timezone"] == "Europe/Berlin"
    assert response.json()["reminders_per_day"] == 3
    service.set_timezone.assert_awaited_once_with(123, "Europe/Berlin")
    service.set_reminders_per_day.assert_awaited_once_with(123, 3)
    service.set_locale.assert_not_awaited()


@pytest.mark.asyncio
async def test_put_settings_own_daily_time(authed_app: FastAPI) -> None:
    service = authed_app.state.user_service
    service.set_daily_reminder_time.return_value = make_user(reminders_per_day=1, daily_reminder_time="21:30")

    async with _client(authed_app) as client:
        response = await client.put("/api/settings", headers=auth_header(), json={"daily_reminder_time": "21:30"})

    assert response.status_code == 200
    assert response.json()["reminders_per_day"] == 1
    assert response.json()["daily_reminder_time"] == "21:30"
    assert response.json()["reminder_options"][0] == {"value": 1, "times": ["21:30"]}
    assert response.json()["reminder_options"][1] == {"value": 2, "times": ["09:00", "19:00"]}
    service.set_daily_reminder_time.assert_awaited_once_with(123, "21:30")


@pytest.mark.asyncio
async def test_put_settings_changes_locale(authed_app: FastAPI) -> None:
    service = authed_app.state.user_service
    service.set_locale.return_value = make_user(preferred_locale="en")

    async with _client(authed_app) as client:
        response = await client.put("/api/settings", headers=auth_header(), json={"locale": "en"})

    assert response.json()["locale"] == "en"
    service.set_locale.assert_awaited_once_with(123, "en")


@pytest.mark.asyncio
async def test_put_settings_with_nothing_returns_the_current_settings(authed_app: FastAPI) -> None:
    async with _client(authed_app) as client:
        response = await client.put("/api/settings", headers=auth_header(), json={})

    assert response.status_code == 200
    assert response.json()["reminders_per_day"] == 2


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("body", "error"),
    [
        ({"locale": "de"}, "invalid_locale"),
        ({"reminders_per_day": 5}, "invalid_reminders"),
        ({"daily_reminder_time": "25:00"}, "invalid_reminder_time"),
        ({"timezone": ""}, "validation_error"),
    ],
)
async def test_put_settings_rejects_bad_values_before_changing_anything(
    authed_app: FastAPI, body: dict[str, object], error: str
) -> None:
    async with _client(authed_app) as client:
        response = await client.put(
            "/api/settings", headers=auth_header(), json={**body, "timezone": body.get("timezone", "Europe/Berlin")}
        )

    assert response.status_code == 422
    assert response.json()["error"] == error
    authed_app.state.user_service.set_timezone.assert_not_awaited()


@pytest.mark.asyncio
async def test_put_settings_unknown_timezone(authed_app: FastAPI) -> None:
    authed_app.state.user_service.set_timezone.side_effect = ValueError("Unknown timezone: Mars/Base")

    async with _client(authed_app) as client:
        response = await client.put("/api/settings", headers=auth_header(), json={"timezone": "Mars/Base"})

    assert response.status_code == 422
    assert response.json()["error"] == "invalid_timezone"


@pytest.mark.asyncio
async def test_settings_need_auth(authed_app: FastAPI) -> None:
    async with _client(authed_app) as client:
        response = await client.put("/api/settings", json={"locale": "en"})

    assert response.status_code == 401
