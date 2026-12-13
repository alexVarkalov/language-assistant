from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Literal

from vocab_bot.exercises import Exercise, Gap, is_correct
from vocab_bot.persistence import ExerciseAnswer, ExerciseRun
from vocab_bot.repositories import ExerciseRepository

# Tries per gap: after the last wrong one the answer is shown and the gap counts as failed.
MAX_TRIES = 3


class ExerciseError(Exception):
    """A request the service refuses; `code` is the API's error code."""

    code = "exercise_error"


class ExerciseNotFound(ExerciseError):
    code = "exercise_not_found"


class RunNotFound(ExerciseError):
    code = "run_not_found"


class GapNotFound(ExerciseError):
    code = "gap_not_found"


class GapSettled(ExerciseError):
    """The gap was already answered right, or its tries are used up (or the whole run is over)."""

    code = "gap_settled"


class EmptyAnswer(ExerciseError):
    code = "empty_answer"


@dataclass(frozen=True)
class ExerciseStats:
    """A user's finished runs of one exercise."""

    runs: int
    best_score: int
    last_score: int
    last_finished_at: datetime


@dataclass(frozen=True)
class GapState:
    tries: int
    correct: bool

    @property
    def settled(self) -> bool:
        return self.correct or self.tries >= MAX_TRIES


@dataclass(frozen=True)
class AnswerOutcome:
    gap_index: int
    correct: bool
    status: Literal["correct", "retry", "failed"]
    tries_used: int
    tries_left: int
    # The expected answer, once the gap is settled (right: the canonical spelling; failed: the reveal).
    answer: str | None
    finished: bool
    score: int  # items right so far
    total: int


def gap_states(answers: Iterable[ExerciseAnswer], gap_count: int) -> list[GapState]:
    tries = [0] * gap_count
    correct = [False] * gap_count
    for answer in answers:
        if 0 <= answer.gap_index < gap_count:
            tries[answer.gap_index] += 1
            correct[answer.gap_index] = correct[answer.gap_index] or answer.correct
    return [GapState(tries=t, correct=c) for t, c in zip(tries, correct, strict=True)]


class ExerciseService:
    """Grammar tests: the exercises loaded from EXERCISES_PATH, and each user's runs through them.

    The server, not the app, counts tries and judges answers, so a reload or a second device cannot
    reset a gap's tries and the stored score is the one the checks gave.
    """

    def __init__(self, exercises: Iterable[Exercise], repo: ExerciseRepository) -> None:
        self._exercises = tuple(exercises)
        self._by_id = {exercise.id: exercise for exercise in self._exercises}
        self._repo = repo

    def list_exercises(self) -> tuple[Exercise, ...]:
        return self._exercises

    def get_exercise(self, exercise_id: str) -> Exercise | None:
        return self._by_id.get(exercise_id)

    async def stats(self, *, user_id: int) -> dict[str, ExerciseStats]:
        runs: dict[str, list[ExerciseRun]] = {}
        for run in await self._repo.finished_runs(user_id):  # oldest first
            runs.setdefault(run.exercise_id, []).append(run)
        return {
            exercise_id: ExerciseStats(
                runs=len(done),
                best_score=max(run.score or 0 for run in done),
                last_score=done[-1].score or 0,
                last_finished_at=done[-1].finished_at or done[-1].started_at,
            )
            for exercise_id, done in runs.items()
        }

    async def start_run(self, *, user_id: int, exercise_id: str, now: datetime | None = None) -> int:
        exercise = self._require(exercise_id)
        return await self._repo.start_run(
            user_id=user_id, exercise_id=exercise.id, gap_count=len(exercise.gaps), now=now or datetime.now(tz=UTC)
        )

    async def answer(
        self, *, user_id: int, run_id: int, gap_index: int, text: str, now: datetime | None = None
    ) -> AnswerOutcome:
        if not text.strip():
            raise EmptyAnswer("the answer is empty")
        run = await self._repo.get_run(run_id=run_id, user_id=user_id)
        if run is None:
            raise RunNotFound(f"no run {run_id}")
        exercise = self._require(run.exercise_id)
        # A file edited mid-run may have fewer gaps; the run's own count is what the score is out of.
        gaps = exercise.gaps
        total = min(run.gap_count, len(gaps))
        if not 0 <= gap_index < total:
            raise GapNotFound(f"no gap {gap_index} in {exercise.id}")
        states = gap_states(run.answers, total)
        if run.finished_at is not None or states[gap_index].settled:
            raise GapSettled(f"gap {gap_index} is already settled")

        gap: Gap = gaps[gap_index]
        correct = is_correct(text, gap)
        now = now or datetime.now(tz=UTC)
        await self._repo.record_answer(
            run_id=run.id, gap_index=gap_index, answer=text.strip(), correct=correct, now=now
        )

        states[gap_index] = GapState(tries=states[gap_index].tries + 1, correct=correct)
        state = states[gap_index]
        score = sum(1 for s in states if s.correct)
        finished = all(s.settled for s in states)
        if finished:
            await self._repo.finish_run(run_id=run.id, score=score, now=now)
        status: Literal["correct", "retry", "failed"] = (
            "correct" if correct else ("failed" if state.settled else "retry")
        )
        return AnswerOutcome(
            gap_index=gap_index,
            correct=correct,
            status=status,
            tries_used=state.tries,
            tries_left=0 if state.settled else MAX_TRIES - state.tries,
            answer=gap.answer if state.settled else None,
            finished=finished,
            score=score,
            total=total,
        )

    def _require(self, exercise_id: str) -> Exercise:
        exercise = self._by_id.get(exercise_id)
        if exercise is None:
            raise ExerciseNotFound(f"no exercise {exercise_id!r}")
        return exercise
