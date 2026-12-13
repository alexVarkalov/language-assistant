from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient

from tests.helpers import make_user
from tests.webapi.conftest import auth_header
from vocab_bot.persistence import PendingTranslation
from vocab_bot.translate import TranslationError


def _client(app: FastAPI) -> AsyncClient:
    return AsyncClient(transport=ASGITransport(app=app), base_url="http://test")


def _pending(**overrides: object) -> PendingTranslation:
    fields: dict[str, object] = {
        "id": "abc123",
        "user_id": 123,
        "source_lang": "PL",
        "target_lang": "RU",
        "source_text": "dom",
        "target_text": "дом",
        "target_options": ("дом", "здание"),
    }
    fields.update(overrides)
    return PendingTranslation(**fields)  # type: ignore[arg-type]


@pytest.fixture
def authed_app(app: FastAPI) -> FastAPI:
    app.state.user_service.record_seen.return_value = make_user(telegram_id=123)
    return app


@pytest.mark.asyncio
async def test_translate_detects_direction_and_returns_options(authed_app: FastAPI) -> None:
    service = authed_app.state.translation_service
    service.translate_and_store_pending.return_value = _pending()

    async with _client(authed_app) as client:
        response = await client.post("/api/translations", json={"text": "  dom "}, headers=auth_header())

    assert response.status_code == 200
    assert response.json() == {
        "id": "abc123",
        "source_text": "dom",
        "source_lang": "PL",
        "target_lang": "RU",
        "options": ["дом", "здание"],
    }
    kwargs = service.translate_and_store_pending.await_args.kwargs
    assert kwargs["user_id"] == 123
    assert kwargs["text"] == "dom"
    assert (kwargs["source_lang"], kwargs["target_lang"]) == ("PL", "RU")
    assert kwargs["client"] is authed_app.state.http_client


@pytest.mark.asyncio
async def test_translate_cyrillic_goes_the_other_way(authed_app: FastAPI) -> None:
    service = authed_app.state.translation_service
    service.translate_and_store_pending.return_value = _pending(source_lang="RU", target_lang="PL")

    async with _client(authed_app) as client:
        await client.post("/api/translations", json={"text": "дом"}, headers=auth_header())

    kwargs = service.translate_and_store_pending.await_args.kwargs
    assert (kwargs["source_lang"], kwargs["target_lang"]) == ("RU", "PL")


@pytest.mark.asyncio
@pytest.mark.parametrize("text", ["", "   ", "x" * 501])
async def test_translate_rejects_empty_or_oversized_text(authed_app: FastAPI, text: str) -> None:
    async with _client(authed_app) as client:
        response = await client.post("/api/translations", json={"text": text}, headers=auth_header())

    assert response.status_code == 422
    authed_app.state.translation_service.translate_and_store_pending.assert_not_awaited()


@pytest.mark.asyncio
async def test_translate_failure_is_502(authed_app: FastAPI) -> None:
    authed_app.state.translation_service.translate_and_store_pending.side_effect = TranslationError("quota")

    async with _client(authed_app) as client:
        response = await client.post("/api/translations", json={"text": "dom"}, headers=auth_header())

    assert response.status_code == 502
    assert response.json() == {"error": "translation_failed", "message": "quota"}


@pytest.mark.asyncio
async def test_translate_unexpected_failure_is_502(authed_app: FastAPI) -> None:
    authed_app.state.translation_service.translate_and_store_pending.side_effect = RuntimeError("boom")

    async with _client(authed_app) as client:
        response = await client.post("/api/translations", json={"text": "dom"}, headers=auth_header())

    assert response.status_code == 502
    assert response.json()["error"] == "translation_failed"


@pytest.mark.asyncio
async def test_translate_needs_auth(authed_app: FastAPI) -> None:
    async with _client(authed_app) as client:
        response = await client.post("/api/translations", json={"text": "dom"})

    assert response.status_code == 401


@pytest.mark.asyncio
async def test_save_saves_the_chosen_option(authed_app: FastAPI) -> None:
    service = authed_app.state.translation_service
    service.save_pending_as_card.return_value = _pending(target_text="здание")
    before = datetime.now(tz=UTC)

    async with _client(authed_app) as client:
        response = await client.post("/api/translations/abc123/save", json={"option_index": 1}, headers=auth_header())

    assert response.status_code == 200
    body = response.json()
    assert body["source_text"] == "dom"
    assert body["target_text"] == "здание"
    assert (body["source_lang"], body["target_lang"]) == ("PL", "RU")
    first_review = datetime.fromisoformat(body["first_review_at"].replace("Z", "+00:00"))
    assert before < first_review + timedelta(seconds=1)
    assert first_review - before <= timedelta(minutes=10, seconds=5)
    service.save_pending_as_card.assert_awaited_once_with(pending_id="abc123", user_id=123, option_index=1)


@pytest.mark.asyncio
async def test_save_defaults_to_the_first_option(authed_app: FastAPI) -> None:
    service = authed_app.state.translation_service
    service.save_pending_as_card.return_value = _pending()

    async with _client(authed_app) as client:
        await client.post("/api/translations/abc123/save", json={}, headers=auth_header())

    service.save_pending_as_card.assert_awaited_once_with(pending_id="abc123", user_id=123, option_index=0)


@pytest.mark.asyncio
async def test_save_unknown_translation_is_404(authed_app: FastAPI) -> None:
    authed_app.state.translation_service.save_pending_as_card.return_value = None

    async with _client(authed_app) as client:
        response = await client.post("/api/translations/gone/save", json={}, headers=auth_header())

    assert response.status_code == 404
    assert response.json()["error"] == "translation_not_found"


@pytest.mark.asyncio
async def test_save_rejects_a_negative_option(authed_app: FastAPI) -> None:
    async with _client(authed_app) as client:
        response = await client.post("/api/translations/abc123/save", json={"option_index": -1}, headers=auth_header())

    assert response.status_code == 422
    authed_app.state.translation_service.save_pending_as_card.assert_not_awaited()


@pytest.mark.asyncio
async def test_import_csv_passes_the_raw_file_and_reports_counts(authed_app: FastAPI) -> None:
    from vocab_bot.services.translation import CsvImportResult

    service = authed_app.state.translation_service
    service.import_csv.return_value = CsvImportResult(added=2, existing=1, skipped=0)
    body = '"question","answer"\n"dom","дом"\n'.encode()

    async with _client(authed_app) as client:
        response = await client.post(
            "/api/cards/import", content=body, headers={**auth_header(), "Content-Type": "text/csv"}
        )

    assert response.status_code == 200
    payload = response.json()
    assert (payload["added"], payload["existing"], payload["skipped"]) == (2, 1, 0)
    service.import_csv.assert_awaited_once_with(user_id=123, data=body)


@pytest.mark.asyncio
async def test_import_csv_unusable_file_is_422_with_its_code(authed_app: FastAPI) -> None:
    from vocab_bot.word_csv import WordCsvError

    authed_app.state.translation_service.import_csv.side_effect = WordCsvError("csv_no_words", "no word pairs")

    async with _client(authed_app) as client:
        response = await client.post("/api/cards/import", content=b"x", headers=auth_header())

    assert response.status_code == 422
    assert response.json()["error"] == "csv_no_words"


@pytest.mark.asyncio
async def test_import_csv_refuses_a_large_body_before_reading_it(authed_app: FastAPI) -> None:
    from vocab_bot.word_csv import MAX_FILE_BYTES

    async with _client(authed_app) as client:
        response = await client.post("/api/cards/import", content=b"a" * (MAX_FILE_BYTES + 1), headers=auth_header())

    assert response.status_code == 413
    authed_app.state.translation_service.import_csv.assert_not_awaited()
