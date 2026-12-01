from __future__ import annotations

from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock, MagicMock

import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient

from tests.helpers import make_user
from tests.webapi.conftest import auth_header
from vocab_bot.persistence import Card
from vocab_bot.services import GradeResult, build_due_card
from vocab_bot.services.speech import SpeechAudio, SpeechUnavailableError

WHEN = datetime(2026, 9, 13, 8, 0, tzinfo=UTC)


def _card(card_id: int = 42) -> Card:
    return Card(
        id=card_id,
        user_id=123,
        source_text="dom",
        target_text="дом",
        source_lang="PL",
        target_lang="RU",
        ease_factor=2.5,
        interval_days=6.0,
        repetition=2,
        next_review_at=WHEN,
    )


def _client(app: FastAPI) -> AsyncClient:
    return AsyncClient(transport=ASGITransport(app=app), base_url="http://test")


@pytest.fixture
def authed_app(app: FastAPI) -> FastAPI:
    app.state.user_service.record_seen.return_value = make_user(telegram_id=123)
    return app


@pytest.mark.asyncio
async def test_queue_returns_resolved_cards(authed_app: FastAPI) -> None:
    review_service = authed_app.state.review_service
    previews = {0: WHEN, 2: WHEN + timedelta(days=2), 3: WHEN + timedelta(days=4), 5: WHEN + timedelta(days=9)}
    review_service.list_due_cards_for_user.return_value = [build_due_card(_card(), "target", previews)]
    review_service.count_due_for_user.return_value = 12

    async with _client(authed_app) as client:
        response = await client.get("/api/reviews/queue", headers=auth_header())

    assert response.status_code == 200
    assert response.json() == {
        "cards": [
            {
                "id": 42,
                "direction": "target",
                "prompt_text": "dom",
                "prompt_lang": "PL",
                "answer_text": "дом",
                "answer_lang": "RU",
                "repetition": 2,
                "interval_days": 6.0,
                "next_review_at": "2026-09-13T08:00:00Z",
                "previews": {
                    "0": "2026-09-13T08:00:00Z",
                    "2": "2026-09-15T08:00:00Z",
                    "3": "2026-09-17T08:00:00Z",
                    "5": "2026-09-22T08:00:00Z",
                },
                "speak": None,
                "details": None,
            }
        ],
        "total_due": 12,
    }
    review_service.list_due_cards_for_user.assert_awaited_once_with(user_id=123, limit=50, first_card_id=None)


@pytest.mark.asyncio
async def test_queue_passes_limit_and_first(authed_app: FastAPI) -> None:
    review_service = authed_app.state.review_service
    review_service.list_due_cards_for_user.return_value = []
    review_service.count_due_for_user.return_value = 0

    async with _client(authed_app) as client:
        response = await client.get("/api/reviews/queue?limit=5&first=42", headers=auth_header())

    assert response.status_code == 200
    review_service.list_due_cards_for_user.assert_awaited_once_with(user_id=123, limit=5, first_card_id=42)


@pytest.mark.asyncio
@pytest.mark.parametrize("query", ["limit=0", "limit=101", "limit=abc", "first=0"])
async def test_queue_rejects_bad_query(authed_app: FastAPI, query: str) -> None:
    async with _client(authed_app) as client:
        response = await client.get(f"/api/reviews/queue?{query}", headers=auth_header())

    assert response.status_code == 422
    assert response.json()["error"] == "validation_error"
    authed_app.state.review_service.list_due_cards_for_user.assert_not_awaited()


@pytest.mark.asyncio
async def test_grade_happy_path(authed_app: FastAPI) -> None:
    review_service = authed_app.state.review_service
    review_service.apply_grade.return_value = GradeResult(
        next_review_at=WHEN, ease_factor=2.6, interval_days=15.0, repetition=3
    )

    async with _client(authed_app) as client:
        response = await client.post("/api/reviews/42/grade", json={"quality": 3}, headers=auth_header())

    assert response.status_code == 200
    assert response.json() == {
        "card_id": 42,
        "next_review_at": "2026-09-13T08:00:00Z",
        "interval_days": 15.0,
        "ease_factor": 2.6,
        "repetition": 3,
    }
    review_service.apply_grade.assert_awaited_once_with(card_id=42, user_id=123, quality=3)


@pytest.mark.asyncio
async def test_grade_accepts_hard(authed_app: FastAPI) -> None:
    review_service = authed_app.state.review_service
    review_service.apply_grade.return_value = GradeResult(
        next_review_at=WHEN, ease_factor=2.5, interval_days=2.0, repetition=3
    )

    async with _client(authed_app) as client:
        response = await client.post("/api/reviews/42/grade", json={"quality": 2}, headers=auth_header())

    assert response.status_code == 200
    review_service.apply_grade.assert_awaited_once_with(card_id=42, user_id=123, quality=2)


@pytest.mark.asyncio
async def test_grade_unknown_card_is_404(authed_app: FastAPI) -> None:
    authed_app.state.review_service.apply_grade.return_value = None

    async with _client(authed_app) as client:
        response = await client.post("/api/reviews/999/grade", json={"quality": 5}, headers=auth_header())

    assert response.status_code == 404
    assert response.json()["error"] == "card_not_found"


@pytest.mark.asyncio
@pytest.mark.parametrize("quality", [1, 4, 7, -1, "good"])
async def test_grade_rejects_unsupported_quality(authed_app: FastAPI, quality: object) -> None:
    async with _client(authed_app) as client:
        response = await client.post("/api/reviews/42/grade", json={"quality": quality}, headers=auth_header())

    assert response.status_code == 422
    authed_app.state.review_service.apply_grade.assert_not_awaited()


@pytest.mark.asyncio
async def test_grade_requires_auth(app: FastAPI) -> None:
    async with _client(app) as client:
        response = await client.post("/api/reviews/42/grade", json={"quality": 3})

    assert response.status_code == 401


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("method", "service_method", "known"), [("POST", "mark_known", True), ("DELETE", "unmark_known", False)]
)
async def test_known_sets_and_clears(authed_app: FastAPI, method: str, service_method: str, known: bool) -> None:
    service = getattr(authed_app.state.review_service, service_method)
    service.return_value = True

    async with _client(authed_app) as client:
        response = await client.request(method, "/api/reviews/42/known", headers=auth_header())

    assert response.status_code == 200
    assert response.json() == {"card_id": 42, "known": known}
    service.assert_awaited_once_with(card_id=42, user_id=123)


@pytest.mark.asyncio
@pytest.mark.parametrize(("method", "service_method"), [("POST", "mark_known"), ("DELETE", "unmark_known")])
async def test_known_unknown_card_is_404(authed_app: FastAPI, method: str, service_method: str) -> None:
    getattr(authed_app.state.review_service, service_method).return_value = False

    async with _client(authed_app) as client:
        response = await client.request(method, "/api/reviews/999/known", headers=auth_header())

    assert response.status_code == 404
    assert response.json()["error"] == "card_not_found"


@pytest.mark.asyncio
@pytest.mark.parametrize("method", ["POST", "DELETE"])
async def test_known_requires_auth(app: FastAPI, method: str) -> None:
    async with _client(app) as client:
        response = await client.request(method, "/api/reviews/42/known")

    assert response.status_code == 401


# --- pronunciation ---------------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_queue_marks_the_face_to_speak(authed_app: FastAPI) -> None:
    authed_app.state.review_service.list_due_cards_for_user.return_value = [build_due_card(_card(), "target")]
    authed_app.state.review_service.count_due_for_user.return_value = 1
    speech = MagicMock()
    speech.speak_face.return_value = "prompt"
    authed_app.state.speech_service = speech

    async with _client(authed_app) as client:
        response = await client.get("/api/reviews/queue", headers=auth_header())

    assert response.json()["cards"][0]["speak"] == "prompt"


@pytest.mark.asyncio
async def test_audio_returns_the_clip(authed_app: FastAPI) -> None:
    speech = AsyncMock()
    speech.audio_for_card.return_value = SpeechAudio(b"ID3-mp3", "audio/mpeg")
    authed_app.state.speech_service = speech

    async with _client(authed_app) as client:
        response = await client.get("/api/reviews/42/audio", headers=auth_header())

    assert response.status_code == 200
    assert response.content == b"ID3-mp3"
    assert response.headers["content-type"] == "audio/mpeg"
    assert "max-age" in response.headers["cache-control"]
    speech.audio_for_card.assert_awaited_once_with(card_id=42, user_id=123)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("setup", "status", "error"),
    [
        ("disabled", 404, "speech_disabled"),
        ("missing", 404, "card_not_found"),
        ("down", 503, "speech_unavailable"),
    ],
)
async def test_audio_errors(authed_app: FastAPI, setup: str, status: int, error: str) -> None:
    if setup == "disabled":
        authed_app.state.speech_service = None
    else:
        speech = AsyncMock()
        if setup == "missing":
            speech.audio_for_card.return_value = None
        else:
            speech.audio_for_card.side_effect = SpeechUnavailableError("offline")
        authed_app.state.speech_service = speech

    async with _client(authed_app) as client:
        response = await client.get("/api/reviews/42/audio", headers=auth_header())

    assert response.status_code == status
    assert response.json()["error"] == error


@pytest.mark.asyncio
async def test_audio_requires_auth(app: FastAPI) -> None:
    async with _client(app) as client:
        response = await client.get("/api/reviews/42/audio")

    assert response.status_code == 401
