from __future__ import annotations

from datetime import datetime

from vocab_bot.db import Database
from vocab_bot.persistence import ExerciseRun


class ExerciseRepository:
    """A user's grammar-test runs and the answers typed in them."""

    def __init__(self, db: Database) -> None:
        self._db = db

    async def start_run(self, *, user_id: int, exercise_id: str, gap_count: int, now: datetime) -> int:
        return await self._db.create_exercise_run(user_id, exercise_id, gap_count, now)

    async def get_run(self, *, run_id: int, user_id: int) -> ExerciseRun | None:
        return await self._db.get_exercise_run(run_id, user_id)

    async def record_answer(self, *, run_id: int, gap_index: int, answer: str, correct: bool, now: datetime) -> None:
        await self._db.add_exercise_answer(run_id, gap_index, answer, correct, now)

    async def finish_run(self, *, run_id: int, score: int, now: datetime) -> None:
        await self._db.finish_exercise_run(run_id, score, now)

    async def finished_runs(self, user_id: int) -> list[ExerciseRun]:
        return await self._db.list_finished_exercise_runs(user_id)
