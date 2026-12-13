from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from tests.helpers import make_user
from vocab_bot.config import Settings
from vocab_bot.handlers import documents as documents_module
from vocab_bot.handlers.documents import on_csv_document
from vocab_bot.services.translation import CsvImportResult
from vocab_bot.word_csv import MAX_FILE_BYTES, WordCsvError


def _settings() -> Settings:
    return Settings(
        bot_token="token",
        deepl_api_key="key",
        deepl_plan="free",
        translator="deepl",
        source_lang="PL",
        target_lang="RU",
        database_url="postgresql+psycopg://postgres:postgres@localhost:5432/language_assistant",
        due_poll_interval=45,
        short_review_interval_minutes=10,
        admin_user_ids=frozenset(),
        wordbank_path=None,
    )


def _ctx() -> SimpleNamespace:
    return SimpleNamespace(
        application=SimpleNamespace(bot_data={"settings": _settings(), "translation_service": AsyncMock()})
    )


def _update(file_size: int = 100, content: bytes = b"dom,\xd0\xb4\xd0\xbe\xd0\xbc\n") -> SimpleNamespace:
    file = SimpleNamespace(download_as_bytearray=AsyncMock(return_value=bytearray(content)))
    document = SimpleNamespace(file_size=file_size, get_file=AsyncMock(return_value=file))
    message = SimpleNamespace(document=document, reply_text=AsyncMock())
    return SimpleNamespace(effective_user=SimpleNamespace(id=5), effective_message=message)


@pytest.mark.asyncio
async def test_imports_and_reports_counts(monkeypatch: pytest.MonkeyPatch) -> None:
    update, context = _update(), _ctx()
    service = context.application.bot_data["translation_service"]
    service.import_csv.return_value = CsvImportResult(added=3, existing=1, skipped=2)
    monkeypatch.setattr(documents_module, "record_user_seen", AsyncMock(return_value=make_user()))

    await on_csv_document(update, context)

    service.import_csv.assert_awaited_once_with(user_id=5, data="dom,дом\n".encode())
    reply = update.effective_message.reply_text.await_args.args[0]
    assert "3" in reply and "1" in reply and "2" in reply


@pytest.mark.asyncio
async def test_blocked_user_is_refused(monkeypatch: pytest.MonkeyPatch) -> None:
    update, context = _update(), _ctx()
    monkeypatch.setattr(documents_module, "record_user_seen", AsyncMock(return_value=make_user(is_allowed=False)))

    await on_csv_document(update, context)

    context.application.bot_data["translation_service"].import_csv.assert_not_awaited()
    update.effective_message.reply_text.assert_awaited_once()


@pytest.mark.asyncio
async def test_large_file_is_not_downloaded(monkeypatch: pytest.MonkeyPatch) -> None:
    update, context = _update(file_size=MAX_FILE_BYTES + 1), _ctx()
    monkeypatch.setattr(documents_module, "record_user_seen", AsyncMock(return_value=make_user()))

    await on_csv_document(update, context)

    update.effective_message.document.get_file.assert_not_awaited()
    assert "512" in update.effective_message.reply_text.await_args.args[0]


@pytest.mark.asyncio
async def test_unusable_file_gets_its_reason(monkeypatch: pytest.MonkeyPatch) -> None:
    update, context = _update(), _ctx()
    context.application.bot_data["translation_service"].import_csv.side_effect = WordCsvError("csv_no_words", "x")
    monkeypatch.setattr(documents_module, "record_user_seen", AsyncMock(return_value=make_user()))

    await on_csv_document(update, context)

    assert "no word pairs" in update.effective_message.reply_text.await_args.args[0]
