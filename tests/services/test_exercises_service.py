from __future__ import annotations

from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock

import pytest

from vocab_bot.exercises import parse_exercise
from vocab_bot.persistence import ExerciseAnswer, ExerciseRun
from vocab_bot.services.exercises import (
    MAX_TRIES,
    EmptyAnswer,
    ExerciseNotFound,
    ExerciseService,
    GapNotFound,
    GapSettled,
    RunNotFound,
)

NOW = datetime(2026, 12, 13, 12, 0, tzinfo=UTC)
EXERCISE = parse_exercise(
    "biernik",
    {
        "topic": "Biernik",
        "title": "1.2",
        "items": [
            {"prompt": "Co lubisz pić? ___.", "hint": "zielona herbata", "answer": "Zieloną herbatę"},
            {"prompt": "Co on ogląda? ___.", "hint": "mecz", "answer": "Mecz"},
        ],
    },
)


def _run(*answers: tuple[int, str, bool], finished: bool = False) -> ExerciseRun:
    return ExerciseRun(
        id=7,
        user_id=42,
        exercise_id="biernik",
        gap_count=2,
        started_at=NOW,
        finished_at=NOW if finished else None,
        score=None,
        answers=tuple(ExerciseAnswer(gap_index=i, answer=a, correct=c) for i, a, c in answers),
    )


@pytest.fixture
def repo() -> AsyncMock:
    repo = AsyncMock()
    repo.get_run.return_value = _run()
    repo.start_run.return_value = 7
    return repo


@pytest.fixture
def service(repo: AsyncMock) -> ExerciseService:
    return ExerciseService([EXERCISE], repo)


@pytest.mark.asyncio
async def test_start_run_records_the_gap_count(service: ExerciseService, repo: AsyncMock) -> None:
    assert await service.start_run(user_id=42, exercise_id="biernik", now=NOW) == 7
    repo.start_run.assert_awaited_once_with(user_id=42, exercise_id="biernik", gap_count=2, now=NOW)


@pytest.mark.asyncio
async def test_start_run_of_an_unknown_exercise(service: ExerciseService) -> None:
    with pytest.raises(ExerciseNotFound):
        await service.start_run(user_id=42, exercise_id="nope")


@pytest.mark.asyncio
async def test_a_right_answer_settles_the_item_and_shows_the_spelling(
    service: ExerciseService, repo: AsyncMock
) -> None:
    outcome = await service.answer(user_id=42, run_id=7, gap_index=0, text=" zieloną herbatę ", now=NOW)

    assert (outcome.status, outcome.correct, outcome.tries_used, outcome.tries_left) == ("correct", True, 1, 0)
    assert outcome.answer == "Zieloną herbatę"
    assert (outcome.finished, outcome.score, outcome.total) == (False, 1, 2)
    repo.record_answer.assert_awaited_once_with(run_id=7, gap_index=0, answer="zieloną herbatę", correct=True, now=NOW)
    repo.finish_run.assert_not_awaited()


@pytest.mark.asyncio
async def test_a_wrong_answer_leaves_tries_and_hides_the_answer(service: ExerciseService) -> None:
    outcome = await service.answer(user_id=42, run_id=7, gap_index=0, text="zielona herbate")

    assert (outcome.status, outcome.tries_left, outcome.answer) == ("retry", MAX_TRIES - 1, None)


@pytest.mark.asyncio
async def test_the_third_miss_fails_the_item_and_reveals_the_answer(service: ExerciseService, repo: AsyncMock) -> None:
    repo.get_run.return_value = _run((0, "a", False), (0, "b", False))

    outcome = await service.answer(user_id=42, run_id=7, gap_index=0, text="c")

    assert (outcome.status, outcome.tries_used, outcome.tries_left) == ("failed", 3, 0)
    assert outcome.answer == "Zieloną herbatę"


@pytest.mark.asyncio
async def test_settling_the_last_item_finishes_the_run_with_the_score(
    service: ExerciseService, repo: AsyncMock
) -> None:
    repo.get_run.return_value = _run((0, "a", False), (0, "b", False), (0, "c", False))

    outcome = await service.answer(user_id=42, run_id=7, gap_index=1, text="mecz", now=NOW)

    assert (outcome.finished, outcome.score, outcome.total) == (True, 1, 2)
    repo.finish_run.assert_awaited_once_with(run_id=7, score=1, now=NOW)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "answers", [((0, "Zieloną herbatę", True),), ((0, "a", False), (0, "b", False), (0, "c", False))]
)
async def test_a_settled_item_takes_no_more_answers(
    service: ExerciseService, repo: AsyncMock, answers: tuple[tuple[int, str, bool], ...]
) -> None:
    repo.get_run.return_value = _run(*answers)

    with pytest.raises(GapSettled):
        await service.answer(user_id=42, run_id=7, gap_index=0, text="x")
    repo.record_answer.assert_not_awaited()


@pytest.mark.asyncio
async def test_a_finished_run_takes_no_more_answers(service: ExerciseService, repo: AsyncMock) -> None:
    repo.get_run.return_value = _run(finished=True)
    with pytest.raises(GapSettled):
        await service.answer(user_id=42, run_id=7, gap_index=1, text="mecz")


@pytest.mark.asyncio
async def test_unknown_run_item_and_empty_answers(service: ExerciseService, repo: AsyncMock) -> None:
    with pytest.raises(GapNotFound):
        await service.answer(user_id=42, run_id=7, gap_index=2, text="x")
    with pytest.raises(EmptyAnswer):
        await service.answer(user_id=42, run_id=7, gap_index=0, text="  ")
    repo.get_run.return_value = None
    with pytest.raises(RunNotFound):
        await service.answer(user_id=42, run_id=8, gap_index=0, text="x")
    repo.record_answer.assert_not_awaited()


@pytest.mark.asyncio
async def test_stats_keep_best_and_last_per_exercise(service: ExerciseService, repo: AsyncMock) -> None:
    def finished(score: int, minutes: int) -> ExerciseRun:
        when = NOW + timedelta(minutes=minutes)
        return ExerciseRun(
            id=minutes, user_id=42, exercise_id="biernik", gap_count=2, started_at=when, finished_at=when, score=score
        )

    repo.finished_runs.return_value = [finished(2, 0), finished(1, 5)]

    stats = await service.stats(user_id=42)

    mine = stats["biernik"]
    assert (mine.runs, mine.best_score, mine.last_score) == (2, 2, 1)
    assert mine.last_finished_at == NOW + timedelta(minutes=5)


@pytest.mark.asyncio
async def test_gaps_of_one_sentence_are_answered_separately(repo: AsyncMock) -> None:
    two_gaps = parse_exercise(
        "celownik",
        {
            "topic": "Celownik",
            "title": "1.2",
            "items": [{"prompt": "___ pomaga Kasia? ___", "answers": ["Komu", "Pani Annie"]}],
        },
    )
    repo.get_run.return_value = ExerciseRun(
        id=7, user_id=42, exercise_id="celownik", gap_count=2, started_at=NOW, finished_at=None, score=None
    )
    service = ExerciseService([two_gaps], repo)

    first = await service.answer(user_id=42, run_id=7, gap_index=0, text="komu")
    second = await service.answer(user_id=42, run_id=7, gap_index=1, text="pani annie")

    assert (first.answer, first.total) == ("Komu", 2)
    assert (second.correct, second.answer) == (True, "Pani Annie")
