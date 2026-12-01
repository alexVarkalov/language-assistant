from __future__ import annotations

import logging
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest
from telegram import Update
from telegram.error import NetworkError, TimedOut

from vocab_bot.handlers.errors import on_error


def _update(*, language_code: str | None = "ru", callback: bool = False) -> MagicMock:
    update = MagicMock(spec=Update)  # passes the handler's isinstance(update, Update) check
    update.effective_message = SimpleNamespace(reply_text=AsyncMock())
    update.effective_user = SimpleNamespace(language_code=language_code)
    update.callback_query = SimpleNamespace(answer=AsyncMock()) if callback else None
    return update


def _ctx(error: Exception) -> SimpleNamespace:
    return SimpleNamespace(error=error)


@pytest.mark.asyncio
async def test_handler_failure_is_logged_and_the_user_is_told(caplog: pytest.LogCaptureFixture) -> None:
    update = _update(language_code="ru-RU")

    with caplog.at_level(logging.ERROR):
        await on_error(update, _ctx(RuntimeError("boom")))

    update.effective_message.reply_text.assert_awaited_once_with("Что-то пошло не так. Попробуйте ещё раз чуть позже.")
    assert any(record.levelno == logging.ERROR and record.exc_info for record in caplog.records)


@pytest.mark.asyncio
async def test_unknown_language_gets_the_default_locale() -> None:
    update = _update(language_code=None)

    await on_error(update, _ctx(RuntimeError("boom")))

    update.effective_message.reply_text.assert_awaited_once_with("Something went wrong. Please try again in a moment.")


@pytest.mark.asyncio
async def test_a_failed_button_press_stops_the_spinner_too() -> None:
    update = _update(callback=True)

    await on_error(update, _ctx(RuntimeError("boom")))

    update.callback_query.answer.assert_awaited_once()
    update.effective_message.reply_text.assert_awaited_once()


@pytest.mark.asyncio
async def test_the_handler_never_raises_when_replying_fails() -> None:
    update = _update(callback=True)
    update.callback_query.answer.side_effect = RuntimeError("already answered")
    update.effective_message.reply_text.side_effect = NetworkError("down")

    await on_error(update, _ctx(RuntimeError("boom")))


@pytest.mark.asyncio
@pytest.mark.parametrize("error", [NetworkError("Bad Gateway"), TimedOut()])
async def test_polling_network_errors_are_only_a_warning(error: Exception, caplog: pytest.LogCaptureFixture) -> None:
    with caplog.at_level(logging.DEBUG):
        await on_error(None, _ctx(error))

    assert [record.levelno for record in caplog.records] == [logging.WARNING]


@pytest.mark.asyncio
async def test_a_job_failure_is_logged_as_an_error(caplog: pytest.LogCaptureFixture) -> None:
    with caplog.at_level(logging.ERROR):
        await on_error(None, _ctx(RuntimeError("due_poll broke")))

    assert [record.levelno for record in caplog.records] == [logging.ERROR]
