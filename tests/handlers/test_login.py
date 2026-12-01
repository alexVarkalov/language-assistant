from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from tests.helpers import make_user
from vocab_bot.config import Settings
from vocab_bot.handlers import login as login_module
from vocab_bot.handlers.login import cmd_login


def _settings() -> Settings:
    return Settings(
        bot_token="token",
        deepl_api_key="key",
        deepl_plan="free",
        translator="deepl",
        source_lang="DE",
        target_lang="RU",
        database_url="postgresql+psycopg://postgres:postgres@localhost:5432/language_assistant",
        due_poll_interval=45,
        short_review_interval_minutes=10,
        admin_user_ids=frozenset(),
        wordbank_path=None,
        webapp_url="https://vocab.example.com",
    )


def _ctx() -> SimpleNamespace:
    auth = AsyncMock()
    auth.issue_login_code.return_value = "042137"
    return SimpleNamespace(application=SimpleNamespace(bot_data={"settings": _settings(), "app_auth_service": auth}))


def _update() -> SimpleNamespace:
    return SimpleNamespace(
        effective_user=SimpleNamespace(id=123),
        effective_message=SimpleNamespace(reply_text=AsyncMock(), reply_html=AsyncMock()),
    )


@pytest.mark.asyncio
async def test_login_sends_a_code_and_where_to_install(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(login_module, "record_user_seen", AsyncMock(return_value=make_user(language_code="ru")))
    update, context = _update(), _ctx()

    await cmd_login(update, context)

    context.application.bot_data["app_auth_service"].issue_login_code.assert_awaited_once_with(123)
    text = update.effective_message.reply_html.await_args.args[0]
    assert "<code>042137</code>" in text
    assert "https://vocab.example.com" in text


@pytest.mark.asyncio
async def test_login_refuses_a_blocked_user(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(login_module, "record_user_seen", AsyncMock(return_value=make_user(is_allowed=False)))
    update, context = _update(), _ctx()

    await cmd_login(update, context)

    context.application.bot_data["app_auth_service"].issue_login_code.assert_not_awaited()
    update.effective_message.reply_text.assert_awaited_once()
    update.effective_message.reply_html.assert_not_awaited()


@pytest.mark.asyncio
async def test_login_without_a_message_does_nothing() -> None:
    update, context = _update(), _ctx()
    update.effective_message = None

    await cmd_login(update, context)

    context.application.bot_data["app_auth_service"].issue_login_code.assert_not_awaited()
