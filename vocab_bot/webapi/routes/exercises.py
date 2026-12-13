from __future__ import annotations

from dataclasses import asdict
from typing import Annotated

from fastapi import APIRouter, Path

from vocab_bot.services.exercises import MAX_TRIES, ExerciseError, ExerciseService
from vocab_bot.webapi.deps import ApiError, CurrentUser, ExerciseServiceDep
from vocab_bot.webapi.schemas import (
    ExerciseAnswerRequest,
    ExerciseAnswerResponse,
    ExerciseItemOut,
    ExerciseResponse,
    ExerciseRunResponse,
    ExercisesResponse,
    ExerciseSummary,
)

router = APIRouter()

# Grammar tests (the Tests tab): fill-in-the-gap exercises loaded from EXERCISES_PATH. The app never gets
# the answers up front: each typed answer is checked here, which counts the tries (MAX_TRIES per gap) and
# reveals the expected answer once a gap is settled.

ExerciseId = Annotated[str, Path(min_length=1, max_length=100)]
RunId = Annotated[int, Path(ge=1)]

_STATUS = {
    "exercise_not_found": 404,
    "run_not_found": 404,
    "gap_not_found": 404,
    "gap_settled": 409,
    "empty_answer": 422,
}


def _require(service: ExerciseService | None) -> ExerciseService:
    if service is None:
        raise ApiError(404, "exercises_disabled", "this deployment has no grammar tests")
    return service


def _api_error(error: ExerciseError) -> ApiError:
    return ApiError(_STATUS.get(error.code, 400), error.code, str(error))


@router.get("/exercises", response_model=ExercisesResponse)
async def list_exercises(user: CurrentUser, exercise_service: ExerciseServiceDep) -> ExercisesResponse:
    service = _require(exercise_service)
    stats = await service.stats(user_id=user.telegram_id)
    summaries = []
    for exercise in service.list_exercises():
        mine = stats.get(exercise.id)
        summaries.append(
            ExerciseSummary(
                id=exercise.id,
                title=exercise.title,
                topic=exercise.topic,
                gap_count=len(exercise.gaps),
                runs=mine.runs if mine else 0,
                best_score=mine.best_score if mine else None,
                last_score=mine.last_score if mine else None,
                last_finished_at=mine.last_finished_at if mine else None,
            )
        )
    return ExercisesResponse(exercises=summaries, max_tries=MAX_TRIES)


@router.get("/exercises/{exercise_id}", response_model=ExerciseResponse)
async def get_exercise(
    exercise_id: ExerciseId, user: CurrentUser, exercise_service: ExerciseServiceDep
) -> ExerciseResponse:
    exercise = _require(exercise_service).get_exercise(exercise_id)
    if exercise is None:
        raise ApiError(404, "exercise_not_found", f"no exercise {exercise_id!r}")
    items = []
    next_gap = 0
    for item in exercise.items:
        gaps = list(range(next_gap, next_gap + len(item.gaps)))
        next_gap += len(item.gaps)
        items.append(ExerciseItemOut(parts=list(item.parts), gaps=gaps, hint=item.hint))
    return ExerciseResponse(
        id=exercise.id,
        topic=exercise.topic,
        title=exercise.title,
        instructions=exercise.instructions,
        items=items,
        gap_count=next_gap,
        max_tries=MAX_TRIES,
    )


@router.post("/exercises/{exercise_id}/runs", response_model=ExerciseRunResponse)
async def start_run(
    exercise_id: ExerciseId, user: CurrentUser, exercise_service: ExerciseServiceDep
) -> ExerciseRunResponse:
    service = _require(exercise_service)
    try:
        run_id = await service.start_run(user_id=user.telegram_id, exercise_id=exercise_id)
    except ExerciseError as error:
        raise _api_error(error) from error
    exercise = service.get_exercise(exercise_id)
    return ExerciseRunResponse(run_id=run_id, exercise_id=exercise_id, total=len(exercise.gaps) if exercise else 0)


@router.post("/exercises/runs/{run_id}/answers", response_model=ExerciseAnswerResponse)
async def answer(
    run_id: RunId, body: ExerciseAnswerRequest, user: CurrentUser, exercise_service: ExerciseServiceDep
) -> ExerciseAnswerResponse:
    service = _require(exercise_service)
    try:
        outcome = await service.answer(
            user_id=user.telegram_id, run_id=run_id, gap_index=body.gap_index, text=body.answer
        )
    except ExerciseError as error:
        raise _api_error(error) from error
    return ExerciseAnswerResponse(**asdict(outcome))
