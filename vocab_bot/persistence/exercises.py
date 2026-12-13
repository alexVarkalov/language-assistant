from __future__ import annotations

import asyncio
from datetime import datetime

from sqlalchemy import select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert

from vocab_bot.persistence.models import ExerciseAnswerRecord, ExerciseRunRecord
from vocab_bot.persistence.types import ExerciseAnswer, ExerciseRun


def _to_run(record: ExerciseRunRecord, answers: tuple[ExerciseAnswer, ...] = ()) -> ExerciseRun:
    return ExerciseRun(
        id=record.id,
        user_id=record.user_id,
        exercise_id=record.exercise_id,
        gap_count=record.gap_count,
        started_at=record.started_at,
        finished_at=record.finished_at,
        score=record.score,
        answers=answers,
    )


class ExerciseStore:
    """Grammar-test runs and the answers typed in them (the exercises themselves are files)."""

    async def create_exercise_run(self, user_id: int, exercise_id: str, gap_count: int, now: datetime) -> int:
        return await asyncio.to_thread(self._create_exercise_run_sync, user_id, exercise_id, gap_count, now)

    def _create_exercise_run_sync(self, user_id: int, exercise_id: str, gap_count: int, now: datetime) -> int:
        with self._session_factory() as session:
            # RETURNING, not session.add(): the id is what the caller needs (and FakeSession can supply it).
            row = session.execute(
                pg_insert(ExerciseRunRecord)
                .values(user_id=user_id, exercise_id=exercise_id, gap_count=gap_count, started_at=now)
                .returning(ExerciseRunRecord.id)
            ).first()
            session.commit()
            return int(row.id)

    async def get_exercise_run(self, run_id: int, user_id: int) -> ExerciseRun | None:
        return await asyncio.to_thread(self._get_exercise_run_sync, run_id, user_id)

    def _get_exercise_run_sync(self, run_id: int, user_id: int) -> ExerciseRun | None:
        """None when the run does not exist or is another user's (the same answer, so no enumeration)."""
        with self._session_factory() as session:
            record = session.scalar(
                select(ExerciseRunRecord).where(ExerciseRunRecord.id == run_id, ExerciseRunRecord.user_id == user_id)
            )
            if record is None:
                return None
            answers = session.scalars(
                select(ExerciseAnswerRecord)
                .where(ExerciseAnswerRecord.run_id == run_id)
                .order_by(ExerciseAnswerRecord.id)
            ).all()
            return _to_run(
                record,
                tuple(ExerciseAnswer(gap_index=a.gap_index, answer=a.answer, correct=a.correct) for a in answers),
            )

    async def add_exercise_answer(self, run_id: int, gap_index: int, answer: str, correct: bool, now: datetime) -> None:
        await asyncio.to_thread(self._add_exercise_answer_sync, run_id, gap_index, answer, correct, now)

    def _add_exercise_answer_sync(self, run_id: int, gap_index: int, answer: str, correct: bool, now: datetime) -> None:
        with self._session_factory() as session:
            session.add(
                ExerciseAnswerRecord(
                    run_id=run_id, gap_index=gap_index, answer=answer, correct=correct, answered_at=now
                )
            )
            session.commit()

    async def finish_exercise_run(self, run_id: int, score: int, now: datetime) -> None:
        await asyncio.to_thread(self._finish_exercise_run_sync, run_id, score, now)

    def _finish_exercise_run_sync(self, run_id: int, score: int, now: datetime) -> None:
        with self._session_factory() as session:
            session.execute(
                update(ExerciseRunRecord)
                .where(ExerciseRunRecord.id == run_id, ExerciseRunRecord.finished_at.is_(None))
                .values(finished_at=now, score=score)
            )
            session.commit()

    async def list_finished_exercise_runs(self, user_id: int) -> list[ExerciseRun]:
        return await asyncio.to_thread(self._list_finished_exercise_runs_sync, user_id)

    def _list_finished_exercise_runs_sync(self, user_id: int) -> list[ExerciseRun]:
        """The user's finished runs of every exercise, oldest first (without their answers)."""
        with self._session_factory() as session:
            records = session.scalars(
                select(ExerciseRunRecord)
                .where(ExerciseRunRecord.user_id == user_id, ExerciseRunRecord.finished_at.is_not(None))
                .order_by(ExerciseRunRecord.finished_at)
            ).all()
            return [_to_run(record) for record in records]
