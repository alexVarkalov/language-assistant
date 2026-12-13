from __future__ import annotations

from datetime import UTC, datetime
from unittest.mock import AsyncMock

import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient

from tests.helpers import make_user
from tests.webapi.conftest import auth_header
from vocab_bot.exercises import parse_exercise
from vocab_bot.persistence import ExerciseRun
from vocab_bot.services.exercises import ExerciseService

NOW = datetime(2026, 12, 13, 12, 0, tzinfo=UTC)
EXERCISE = parse_exercise(
    "biernik-1.2",
    {
        "topic": "Biernik",
        "title": "1.2 Proszę uzupełnić",
        "instructions": "Wpisz.",
        "items": [
            {"prompt": "Co lubisz pić? ___ (zielona herbata).", "answer": "Zieloną herbatę"},
            {"prompt": "___ ogląda? ___.", "hint": "mecz", "answers": ["Kto", "Mecz"]},
        ],
    },
)


def _client(app: FastAPI) -> AsyncClient:
    return AsyncClient(transport=ASGITransport(app=app), base_url="http://test")


@pytest.fixture
def repo() -> AsyncMock:
    repo = AsyncMock()
    repo.finished_runs.return_value = []
    repo.start_run.return_value = 7
    repo.get_run.return_value = ExerciseRun(
        id=7, user_id=123, exercise_id="biernik-1.2", gap_count=3, started_at=NOW, finished_at=None, score=None
    )
    return repo


@pytest.fixture
def exercise_app(app: FastAPI, repo: AsyncMock) -> FastAPI:
    app.state.user_service.record_seen.return_value = make_user(telegram_id=123)
    app.state.exercise_service = ExerciseService([EXERCISE], repo)
    return app


@pytest.mark.asyncio
async def test_list_shows_exercises_with_the_users_results(exercise_app: FastAPI, repo: AsyncMock) -> None:
    repo.finished_runs.return_value = [
        ExerciseRun(id=1, user_id=123, exercise_id="biernik-1.2", gap_count=3, started_at=NOW, finished_at=NOW, score=1)
    ]
    async with _client(exercise_app) as client:
        response = await client.get("/api/exercises", headers=auth_header())

    assert response.status_code == 200
    assert response.json() == {
        "exercises": [
            {
                "id": "biernik-1.2",
                "topic": "Biernik",
                "title": "1.2 Proszę uzupełnić",
                "gap_count": 3,
                "runs": 1,
                "best_score": 1,
                "last_score": 1,
                "last_finished_at": "2026-12-13T12:00:00Z",
            }
        ],
        "max_tries": 3,
    }
    repo.finished_runs.assert_awaited_once_with(123)


@pytest.mark.asyncio
async def test_an_exercise_comes_without_its_answers(exercise_app: FastAPI) -> None:
    async with _client(exercise_app) as client:
        response = await client.get("/api/exercises/biernik-1.2", headers=auth_header())

    body = response.json()
    assert response.status_code == 200
    assert body["items"] == [
        {"parts": ["Co lubisz pić? ", " (zielona herbata)."], "gaps": [0], "hint": None},
        {"parts": ["", " ogląda? ", "."], "gaps": [1, 2], "hint": "mecz"},
    ]
    assert (body["topic"], body["instructions"], body["gap_count"]) == ("Biernik", "Wpisz.", 3)
    assert "Zieloną" not in response.text and "Kto" not in response.text


@pytest.mark.asyncio
async def test_start_and_answer(exercise_app: FastAPI, repo: AsyncMock) -> None:
    async with _client(exercise_app) as client:
        started = await client.post("/api/exercises/biernik-1.2/runs", headers=auth_header())
        answered = await client.post(
            "/api/exercises/runs/7/answers", headers=auth_header(), json={"gap_index": 0, "answer": "zielona herbate"}
        )

    assert started.json() == {"run_id": 7, "exercise_id": "biernik-1.2", "total": 3}
    assert answered.status_code == 200
    assert answered.json() == {
        "gap_index": 0,
        "correct": False,
        "status": "retry",
        "tries_used": 1,
        "tries_left": 2,
        "answer": None,
        "finished": False,
        "score": 0,
        "total": 3,
    }
    repo.get_run.assert_awaited_once_with(run_id=7, user_id=123)


@pytest.mark.asyncio
async def test_bearer_sessions_work_too(exercise_app: FastAPI) -> None:
    exercise_app.state.app_auth_service.user_for_token.return_value = 123
    exercise_app.state.user_service.get_user.return_value = make_user(telegram_id=123)

    async with _client(exercise_app) as client:
        response = await client.get("/api/exercises", headers={"Authorization": "Bearer token"})

    assert response.status_code == 200


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("method", "path", "body", "status", "error"),
    [
        ("get", "/api/exercises/nope", None, 404, "exercise_not_found"),
        ("post", "/api/exercises/nope/runs", None, 404, "exercise_not_found"),
        ("post", "/api/exercises/runs/7/answers", {"gap_index": 5, "answer": "x"}, 404, "gap_not_found"),
        ("post", "/api/exercises/runs/7/answers", {"gap_index": 0, "answer": " "}, 422, "empty_answer"),
        ("post", "/api/exercises/runs/7/answers", {"gap_index": 0, "answer": ""}, 422, "validation_error"),
    ],
)
async def test_errors(
    exercise_app: FastAPI, method: str, path: str, body: dict | None, status: int, error: str
) -> None:
    async with _client(exercise_app) as client:
        response = await client.request(method, path, headers=auth_header(), json=body)

    assert (response.status_code, response.json()["error"]) == (status, error)


@pytest.mark.asyncio
async def test_a_settled_item_is_a_conflict(exercise_app: FastAPI, repo: AsyncMock) -> None:
    repo.get_run.return_value = ExerciseRun(
        id=7, user_id=123, exercise_id="biernik-1.2", gap_count=3, started_at=NOW, finished_at=NOW, score=2
    )
    async with _client(exercise_app) as client:
        response = await client.post(
            "/api/exercises/runs/7/answers", headers=auth_header(), json={"gap_index": 0, "answer": "x"}
        )

    assert (response.status_code, response.json()["error"]) == (409, "gap_settled")


@pytest.mark.asyncio
async def test_without_exercises_path_the_feature_is_off(app: FastAPI) -> None:
    app.state.user_service.record_seen.return_value = make_user(telegram_id=123)
    app.state.exercise_service = None
    async with _client(app) as client:
        response = await client.get("/api/exercises", headers=auth_header())

    assert (response.status_code, response.json()["error"]) == (404, "exercises_disabled")


@pytest.mark.asyncio
async def test_requires_auth(exercise_app: FastAPI) -> None:
    async with _client(exercise_app) as client:
        response = await client.get("/api/exercises")
    assert response.status_code == 401
