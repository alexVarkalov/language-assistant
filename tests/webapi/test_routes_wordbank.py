from __future__ import annotations

from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock

import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient

from tests.helpers import make_user
from tests.webapi.conftest import auth_header, make_settings
from vocab_bot.persistence import Card
from vocab_bot.services.wordbank import WordbankService
from vocab_bot.wordbank import Section, Topic, WordEntry


def _client(app: FastAPI) -> AsyncClient:
    return AsyncClient(transport=ASGITransport(app=app), base_url="http://test")


def _sections() -> tuple[Section, ...]:
    return (
        Section(
            title="Основы",
            topics=(
                Topic(number=1, title="Местоимения", words=(WordEntry("я", "ja"), WordEntry("ты", "ty"))),
                Topic(number=2, title="Дом", words=(WordEntry("дом", "dom"),)),
            ),
        ),
        Section(
            title="Еда",
            book="Goethe A1",
            topics=(Topic(number=10001, title="Еда", words=(WordEntry("яблоко", "jabłko"),)),),
        ),
    )


def _card(foreign: str, ru: str) -> Card:
    return Card(
        id=1,
        user_id=123,
        source_text=foreign,
        target_text=ru,
        source_lang="PL",
        target_lang="RU",
        ease_factor=2.5,
        interval_days=1.0,
        repetition=0,
        next_review_at=datetime(2026, 12, 2, tzinfo=UTC),
    )


@pytest.fixture
def card_repo() -> AsyncMock:
    repo = AsyncMock()
    repo.list_for_user.return_value = [_card("ja", "я")]
    repo.insert_if_missing.return_value = True
    return repo


@pytest.fixture
def wb_app(app: FastAPI, card_repo: AsyncMock) -> FastAPI:
    # A real service over a mocked repository: the routes' shape and the service's progress logic together.
    app.state.wordbank_service = WordbankService(_sections(), card_repo, make_settings())
    app.state.user_service.record_seen.return_value = make_user(telegram_id=123)
    return app


@pytest.mark.asyncio
async def test_wordbank_lists_books_sections_and_topics_with_progress(wb_app: FastAPI) -> None:
    async with _client(wb_app) as client:
        response = await client.get("/api/wordbank", headers=auth_header())

    assert response.status_code == 200
    assert response.json() == {
        "books": [
            {
                "title": "",
                "sections": [
                    {
                        "title": "Основы",
                        "topics": [
                            {"number": 1, "title": "Местоимения", "word_count": 2, "added_count": 1},
                            {"number": 2, "title": "Дом", "word_count": 1, "added_count": 0},
                        ],
                    }
                ],
            },
            {
                "title": "Goethe A1",
                "sections": [
                    {
                        "title": "Еда",
                        "topics": [{"number": 10001, "title": "Еда", "word_count": 1, "added_count": 0}],
                    }
                ],
            },
        ]
    }


@pytest.mark.asyncio
async def test_topic_preview_lists_all_words(wb_app: FastAPI) -> None:
    async with _client(wb_app) as client:
        response = await client.get("/api/wordbank/topics/1", headers=auth_header())

    assert response.status_code == 200
    assert response.json() == {
        "number": 1,
        "title": "Местоимения",
        "book": "",
        "section": "Основы",
        "words": [{"ru": "я", "foreign": "ja", "in_cards": True}, {"ru": "ты", "foreign": "ty", "in_cards": False}],
        "added_count": 1,
    }


@pytest.mark.asyncio
async def test_add_topic_adds_the_words_and_reports_counts(wb_app: FastAPI, card_repo: AsyncMock) -> None:
    before = datetime.now(tz=UTC)
    async with _client(wb_app) as client:
        response = await client.post("/api/wordbank/topics/2", headers=auth_header())

    assert response.status_code == 200
    body = response.json()
    first_review = datetime.fromisoformat(body.pop("first_review_at"))
    assert body == {"topic_title": "Дом", "added": 1, "skipped": 0, "enriched": 0, "folded": 0}
    assert before + timedelta(minutes=9) < first_review < before + timedelta(minutes=11)
    assert card_repo.insert_if_missing.await_args.kwargs["user_id"] == 123


@pytest.mark.asyncio
async def test_add_topic_adds_only_the_ticked_words(wb_app: FastAPI, card_repo: AsyncMock) -> None:
    async with _client(wb_app) as client:
        response = await client.post("/api/wordbank/topics/1", headers=auth_header(), json={"words": ["ty"]})

    assert response.status_code == 200
    assert (response.json()["added"], response.json()["skipped"]) == (1, 0)
    (insert,) = card_repo.insert_if_missing.await_args_list
    assert {insert.kwargs["source_text"], insert.kwargs["target_text"]} == {"ty", "ты"}


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("words", "error"), [(["ty", "dom"], "unknown_words"), ([], "validation_error"), ("ty", "validation_error")]
)
async def test_add_topic_rejects_a_bad_selection(
    wb_app: FastAPI, card_repo: AsyncMock, words: object, error: str
) -> None:
    async with _client(wb_app) as client:
        response = await client.post("/api/wordbank/topics/1", headers=auth_header(), json={"words": words})

    assert response.status_code == 422
    assert response.json()["error"] == error
    card_repo.insert_if_missing.assert_not_awaited()


@pytest.mark.asyncio
@pytest.mark.parametrize(("method", "path"), [("GET", "/api/wordbank/topics/99"), ("POST", "/api/wordbank/topics/99")])
async def test_unknown_topic_is_404(wb_app: FastAPI, method: str, path: str) -> None:
    async with _client(wb_app) as client:
        response = await client.request(method, path, headers=auth_header())

    assert response.status_code == 404
    assert response.json()["error"] == "topic_not_found"


@pytest.mark.asyncio
@pytest.mark.parametrize(("method", "path"), [("GET", "/api/wordbank"), ("POST", "/api/wordbank/topics/1")])
async def test_no_wordbank_is_404(app: FastAPI, method: str, path: str) -> None:
    app.state.user_service.record_seen.return_value = make_user()

    async with _client(app) as client:
        response = await client.request(method, path, headers=auth_header())

    assert response.status_code == 404
    assert response.json()["error"] == "wordbank_disabled"


@pytest.mark.asyncio
async def test_wordbank_needs_auth(wb_app: FastAPI) -> None:
    async with _client(wb_app) as client:
        response = await client.get("/api/wordbank")

    assert response.status_code == 401
