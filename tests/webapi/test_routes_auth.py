from __future__ import annotations

import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient

from tests.helpers import make_user
from tests.webapi.conftest import make_settings
from vocab_bot.services import LoginResult, TooManyLoginAttempts
from vocab_bot.webapi.app import create_app


def _client(app: FastAPI) -> AsyncClient:
    return AsyncClient(transport=ASGITransport(app=app), base_url="http://test")


@pytest.mark.asyncio
async def test_login_trades_a_code_for_a_token(app: FastAPI) -> None:
    app.state.app_auth_service.redeem_login_code.return_value = LoginResult(token="tok", user_id=123)

    async with _client(app) as client:
        response = await client.post("/api/auth/login", json={"code": "123456"})

    assert response.status_code == 200
    assert response.json() == {"token": "tok"}
    app.state.app_auth_service.redeem_login_code.assert_awaited_once_with("123456")


@pytest.mark.asyncio
async def test_login_with_a_wrong_code_is_401(app: FastAPI) -> None:
    app.state.app_auth_service.redeem_login_code.return_value = None

    async with _client(app) as client:
        response = await client.post("/api/auth/login", json={"code": "000000"})

    assert response.status_code == 401
    assert response.json()["error"] == "invalid_code"


@pytest.mark.asyncio
async def test_login_when_throttled_is_429(app: FastAPI) -> None:
    app.state.app_auth_service.redeem_login_code.side_effect = TooManyLoginAttempts

    async with _client(app) as client:
        response = await client.post("/api/auth/login", json={"code": "000000"})

    assert response.status_code == 429
    assert response.json()["error"] == "too_many_attempts"


@pytest.mark.asyncio
async def test_login_rejects_an_oversized_code(app: FastAPI) -> None:
    async with _client(app) as client:
        response = await client.post("/api/auth/login", json={"code": "1" * 100})

    assert response.status_code == 422
    app.state.app_auth_service.redeem_login_code.assert_not_awaited()


@pytest.mark.asyncio
async def test_logout_revokes_the_bearer_token(app: FastAPI) -> None:
    async with _client(app) as client:
        response = await client.post("/api/auth/logout", headers={"Authorization": "Bearer tok"})

    assert response.status_code == 204
    app.state.app_auth_service.sign_out.assert_awaited_once_with("tok")


@pytest.mark.asyncio
async def test_logout_without_a_token_is_a_no_op(app: FastAPI) -> None:
    async with _client(app) as client:
        response = await client.post("/api/auth/logout")

    assert response.status_code == 204
    app.state.app_auth_service.sign_out.assert_not_awaited()


@pytest.mark.asyncio
async def test_bearer_token_identifies_the_user(app: FastAPI) -> None:
    app.state.app_auth_service.user_for_token.return_value = 123
    app.state.user_service.get_user.return_value = make_user(telegram_id=123, is_allowed=True)
    app.state.review_service.count_due_for_user.return_value = 4

    async with _client(app) as client:
        response = await client.get("/api/me", headers={"Authorization": "Bearer tok"})

    assert response.status_code == 200
    assert response.json()["telegram_id"] == 123
    app.state.app_auth_service.user_for_token.assert_awaited_once_with("tok")
    app.state.user_service.record_seen.assert_not_awaited()


@pytest.mark.asyncio
async def test_unknown_bearer_token_is_401(app: FastAPI) -> None:
    app.state.app_auth_service.user_for_token.return_value = None

    async with _client(app) as client:
        response = await client.get("/api/me", headers={"Authorization": "Bearer nope"})

    assert response.status_code == 401
    assert response.json()["error"] == "invalid_session"
    app.state.user_service.get_user.assert_not_awaited()


@pytest.mark.asyncio
async def test_bearer_token_of_a_vanished_user_is_401(app: FastAPI) -> None:
    app.state.app_auth_service.user_for_token.return_value = 123
    app.state.user_service.get_user.return_value = None

    async with _client(app) as client:
        response = await client.get("/api/me", headers={"Authorization": "Bearer tok"})

    assert response.status_code == 401
    assert response.json()["error"] == "invalid_session"


@pytest.mark.asyncio
async def test_bearer_token_of_a_blocked_user_is_403(app: FastAPI) -> None:
    app.state.app_auth_service.user_for_token.return_value = 123
    app.state.user_service.get_user.return_value = make_user(telegram_id=123, is_allowed=False)

    async with _client(app) as client:
        response = await client.get("/api/me", headers={"Authorization": "Bearer tok"})

    assert response.status_code == 403
    assert response.json()["error"] == "access_disabled"


@pytest.mark.asyncio
async def test_manifest_names_the_app_after_the_foreign_language(app: FastAPI) -> None:
    app.state.settings = make_settings(source_lang="RU", target_lang="DE", native_lang="RU")

    async with _client(app) as client:
        response = await client.get("/api/manifest.webmanifest")

    assert response.status_code == 200
    assert response.headers["content-type"].startswith("application/manifest+json")
    body = response.json()
    assert body["short_name"] == "Vocab DE"
    assert body["name"] == "Vocab RU↔DE"
    assert body["display"] == "standalone"
    assert {icon["sizes"] for icon in body["icons"]} == {"192x192", "512x512"}


@pytest.mark.asyncio
async def test_manifest_uses_app_name_when_set(app: FastAPI) -> None:
    app.state.settings = make_settings(source_lang="RU", target_lang="DE", native_lang="RU", app_name="Vocab")

    async with _client(app) as client:
        body = (await client.get("/api/manifest.webmanifest")).json()

    assert (body["name"], body["short_name"]) == ("Vocab", "Vocab")


@pytest.mark.asyncio
async def test_manifest_without_native_lang_names_both_languages() -> None:
    app = create_app(make_settings(source_lang="PL", target_lang="RU"), db=object())  # type: ignore[arg-type]

    async with _client(app) as client:
        response = await client.get("/api/manifest.webmanifest")

    assert response.json()["short_name"] == "Vocab PL↔RU"
