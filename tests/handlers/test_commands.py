from __future__ import annotations

from datetime import UTC, datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from tests.helpers import make_user
from vocab_bot.config import Settings
from vocab_bot.handlers import commands as commands_module
from vocab_bot.handlers.commands import (
    cmd_locale,
    cmd_menu,
    cmd_reminders,
    cmd_start,
    cmd_timezone,
    cmd_users,
)


def _settings(webapp_url: str | None = None) -> Settings:
    return Settings(
        bot_token="token",
        deepl_api_key="key",
        deepl_plan="free",
        translator="deepl",
        source_lang="EN",
        target_lang="RU",
        database_url="postgresql+psycopg://postgres:postgres@localhost:5432/language_assistant",
        due_poll_interval=45,
        short_review_interval_minutes=10,
        admin_user_ids=frozenset({999}),
        wordbank_path=None,
        webapp_url=webapp_url,
    )


def _ctx(args: list[str] | None = None, webapp_url: str | None = None) -> SimpleNamespace:
    return SimpleNamespace(
        args=list(args or []),
        application=SimpleNamespace(
            bot_data={
                "settings": _settings(webapp_url),
                "user_service": AsyncMock(),
            }
        ),
    )


def _update(with_user: bool = True, with_message: bool = True) -> SimpleNamespace:
    return SimpleNamespace(
        effective_user=SimpleNamespace(id=123) if with_user else None,
        effective_message=SimpleNamespace(
            reply_text=AsyncMock(),
            reply_html=AsyncMock(),
        )
        if with_message
        else None,
    )


@pytest.mark.asyncio
async def test_cmd_start_no_message_returns(monkeypatch: pytest.MonkeyPatch) -> None:
    update = _update(with_message=False)
    context = _ctx()
    monkeypatch.setattr(commands_module, "record_user_seen", AsyncMock(return_value=make_user()))

    await cmd_start(update, context)


@pytest.mark.asyncio
async def test_cmd_start_access_disabled(monkeypatch: pytest.MonkeyPatch) -> None:
    update = _update()
    context = _ctx()
    monkeypatch.setattr(commands_module, "record_user_seen", AsyncMock(return_value=make_user(is_allowed=False)))

    await cmd_start(update, context)

    update.effective_message.reply_text.assert_awaited_once()


@pytest.mark.asyncio
async def test_cmd_start_happy_path(monkeypatch: pytest.MonkeyPatch) -> None:
    update = _update()
    context = _ctx()
    monkeypatch.setattr(
        commands_module,
        "record_user_seen",
        AsyncMock(return_value=make_user(is_allowed=True, timezone="UTC", preferred_locale="en")),
    )

    await cmd_start(update, context)

    update.effective_message.reply_html.assert_awaited_once()
    text = update.effective_message.reply_html.await_args.args[0]
    assert "menu button" in text
    assert "Reminders: once a day at 09:00 (UTC)" in text


@pytest.mark.asyncio
async def test_cmd_users_requires_admin(monkeypatch: pytest.MonkeyPatch) -> None:
    update = _update()
    context = _ctx()
    monkeypatch.setattr(commands_module, "require_admin", AsyncMock(return_value=False))

    await cmd_users(update, context)

    update.effective_message.reply_text.assert_not_awaited()


@pytest.mark.asyncio
async def test_cmd_users_empty_list(monkeypatch: pytest.MonkeyPatch) -> None:
    update = _update()
    context = _ctx()
    monkeypatch.setattr(commands_module, "require_admin", AsyncMock(return_value=True))
    context.application.bot_data["user_service"].list_recent.return_value = []

    await cmd_users(update, context)

    update.effective_message.reply_text.assert_awaited_once()


@pytest.mark.asyncio
async def test_cmd_users_formats_rows(monkeypatch: pytest.MonkeyPatch) -> None:
    update = _update()
    context = _ctx()
    monkeypatch.setattr(commands_module, "require_admin", AsyncMock(return_value=True))
    user1 = make_user(telegram_id=1, username="a")
    user2 = make_user(
        telegram_id=2,
        username=None,
        first_name="B",
        last_name="C",
        is_allowed=False,
        timezone="UTC",
        last_seen_at=datetime(2026, 1, 1, tzinfo=UTC),
    )
    context.application.bot_data["user_service"].list_recent.return_value = [user1, user2]

    await cmd_users(update, context)

    update.effective_message.reply_text.assert_awaited_once()


@pytest.mark.asyncio
async def test_cmd_timezone_missing_user_or_message_returns(monkeypatch: pytest.MonkeyPatch) -> None:
    context = _ctx()
    monkeypatch.setattr(commands_module, "record_user_seen", AsyncMock(return_value=make_user()))

    await cmd_timezone(_update(with_user=False), context)
    await cmd_timezone(_update(with_message=False), context)


@pytest.mark.asyncio
async def test_cmd_timezone_current(monkeypatch: pytest.MonkeyPatch) -> None:
    update = _update()
    context = _ctx([])
    monkeypatch.setattr(commands_module, "record_user_seen", AsyncMock(return_value=make_user(is_allowed=True)))

    await cmd_timezone(update, context)

    update.effective_message.reply_text.assert_awaited_once()


@pytest.mark.asyncio
async def test_cmd_timezone_invalid(monkeypatch: pytest.MonkeyPatch) -> None:
    update = _update()
    context = _ctx(["Bad/Zone"])
    monkeypatch.setattr(commands_module, "record_user_seen", AsyncMock(return_value=make_user(is_allowed=True)))
    context.application.bot_data["user_service"].set_timezone.side_effect = ValueError("bad")

    await cmd_timezone(update, context)

    update.effective_message.reply_text.assert_awaited_once()


@pytest.mark.asyncio
async def test_cmd_timezone_updated(monkeypatch: pytest.MonkeyPatch) -> None:
    update = _update()
    context = _ctx(["UTC"])
    monkeypatch.setattr(commands_module, "record_user_seen", AsyncMock(return_value=make_user(is_allowed=True)))
    context.application.bot_data["user_service"].set_timezone.return_value = make_user(timezone="UTC")

    await cmd_timezone(update, context)

    update.effective_message.reply_text.assert_awaited_once()


@pytest.mark.asyncio
async def test_cmd_locale_current_when_no_args(monkeypatch: pytest.MonkeyPatch) -> None:
    update = _update()
    context = _ctx([])
    monkeypatch.setattr(
        commands_module, "record_user_seen", AsyncMock(return_value=make_user(is_allowed=True, preferred_locale="en"))
    )

    await cmd_locale(update, context)

    update.effective_message.reply_text.assert_awaited_once()


@pytest.mark.asyncio
async def test_cmd_locale_unsupported(monkeypatch: pytest.MonkeyPatch) -> None:
    update = _update()
    context = _ctx(["de"])
    monkeypatch.setattr(
        commands_module, "record_user_seen", AsyncMock(return_value=make_user(is_allowed=True, preferred_locale="en"))
    )

    await cmd_locale(update, context)

    update.effective_message.reply_text.assert_awaited_once()


@pytest.mark.asyncio
async def test_cmd_locale_updated(monkeypatch: pytest.MonkeyPatch) -> None:
    update = _update()
    context = _ctx(["ru"])
    monkeypatch.setattr(
        commands_module, "record_user_seen", AsyncMock(return_value=make_user(is_allowed=True, preferred_locale="en"))
    )
    context.application.bot_data["user_service"].set_locale.return_value = make_user(
        is_allowed=True, preferred_locale="ru"
    )

    await cmd_locale(update, context)

    context.application.bot_data["user_service"].set_locale.assert_awaited_once_with(123, "ru")
    update.effective_message.reply_text.assert_awaited_once()


@pytest.mark.asyncio
async def test_cmd_menu(monkeypatch: pytest.MonkeyPatch) -> None:
    update = _update()
    context = _ctx([])
    monkeypatch.setattr(
        commands_module, "record_user_seen", AsyncMock(return_value=make_user(is_allowed=True, preferred_locale="en"))
    )

    await cmd_menu(update, context)

    update.effective_message.reply_html.assert_awaited_once()


@pytest.mark.asyncio
async def test_cmd_reminders_current_when_no_args(monkeypatch: pytest.MonkeyPatch) -> None:
    update = _update()
    context = _ctx([])
    monkeypatch.setattr(
        commands_module,
        "record_user_seen",
        AsyncMock(return_value=make_user(is_allowed=True, timezone="Europe/Warsaw", reminders_per_day=2)),
    )

    await cmd_reminders(update, context)

    update.effective_message.reply_text.assert_awaited_once()
    text = update.effective_message.reply_text.await_args.args[0]
    assert "2 times a day at 09:00, 19:00 (Europe/Warsaw)" in text
    context.application.bot_data["user_service"].set_reminders_per_day.assert_not_awaited()


@pytest.mark.asyncio
@pytest.mark.parametrize("arg", ["0", "4", "two", ""])
async def test_cmd_reminders_rejects_invalid_option(monkeypatch: pytest.MonkeyPatch, arg: str) -> None:
    update = _update()
    context = _ctx([arg])
    monkeypatch.setattr(commands_module, "record_user_seen", AsyncMock(return_value=make_user(is_allowed=True)))

    await cmd_reminders(update, context)

    context.application.bot_data["user_service"].set_reminders_per_day.assert_not_awaited()
    assert "1, 2 or 3" in update.effective_message.reply_text.await_args.args[0]


@pytest.mark.asyncio
async def test_cmd_reminders_updates(monkeypatch: pytest.MonkeyPatch) -> None:
    update = _update()
    context = _ctx(["3"])
    monkeypatch.setattr(commands_module, "record_user_seen", AsyncMock(return_value=make_user(is_allowed=True)))
    context.application.bot_data["user_service"].set_reminders_per_day.return_value = make_user(reminders_per_day=3)

    await cmd_reminders(update, context)

    context.application.bot_data["user_service"].set_reminders_per_day.assert_awaited_once_with(123, 3)
    text = update.effective_message.reply_text.await_args.args[0]
    assert "3 times a day at 09:00, 14:00, 19:00 (UTC)" in text


@pytest.mark.asyncio
@pytest.mark.parametrize("args", [["08:30"], ["1", "8:30"], ["8.30"]])
async def test_cmd_reminders_own_time(monkeypatch: pytest.MonkeyPatch, args: list[str]) -> None:
    update = _update()
    context = _ctx(args)
    monkeypatch.setattr(commands_module, "record_user_seen", AsyncMock(return_value=make_user(is_allowed=True)))
    service = context.application.bot_data["user_service"]
    service.set_daily_reminder_time.return_value = make_user(reminders_per_day=1, daily_reminder_time="08:30")

    await cmd_reminders(update, context)

    service.set_daily_reminder_time.assert_awaited_once_with(123, "08:30")
    service.set_reminders_per_day.assert_not_awaited()
    assert "once a day at 08:30 (UTC)" in update.effective_message.reply_text.await_args.args[0]


@pytest.mark.asyncio
@pytest.mark.parametrize("args", [["2", "08:30"], ["25:00"], ["1", "2"]])
async def test_cmd_reminders_rejects_bad_time(monkeypatch: pytest.MonkeyPatch, args: list[str]) -> None:
    update = _update()
    context = _ctx(args)
    monkeypatch.setattr(commands_module, "record_user_seen", AsyncMock(return_value=make_user(is_allowed=True)))

    await cmd_reminders(update, context)

    context.application.bot_data["user_service"].set_daily_reminder_time.assert_not_awaited()
    context.application.bot_data["user_service"].set_reminders_per_day.assert_not_awaited()
    assert "/reminders 08:30" in update.effective_message.reply_text.await_args.args[0]


@pytest.mark.asyncio
async def test_cmd_reminders_access_disabled(monkeypatch: pytest.MonkeyPatch) -> None:
    update = _update()
    context = _ctx(["2"])
    monkeypatch.setattr(commands_module, "record_user_seen", AsyncMock(return_value=make_user(is_allowed=False)))

    await cmd_reminders(update, context)

    context.application.bot_data["user_service"].set_reminders_per_day.assert_not_awaited()
    update.effective_message.reply_text.assert_awaited_once()
