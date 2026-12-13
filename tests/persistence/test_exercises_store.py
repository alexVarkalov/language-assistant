from __future__ import annotations

from datetime import UTC, datetime
from types import SimpleNamespace

from sqlalchemy.dialects import postgresql

from tests.persistence.fakes import FakeSession, FakeSessionFactory
from vocab_bot.persistence import ExerciseAnswer
from vocab_bot.persistence.exercises import ExerciseStore
from vocab_bot.persistence.models import ExerciseAnswerRecord

NOW = datetime(2026, 12, 13, 12, 0, tzinfo=UTC)


class Store(ExerciseStore):
    def __init__(self, session: FakeSession) -> None:
        self._session_factory = FakeSessionFactory(session)


def _sql(stmt: object) -> str:
    return str(stmt.compile(dialect=postgresql.dialect()))  # type: ignore[attr-defined]


def _run_record(**overrides: object) -> SimpleNamespace:
    fields = {
        "id": 7,
        "user_id": 42,
        "exercise_id": "biernik-1.2",
        "gap_count": 9,
        "started_at": NOW,
        "finished_at": None,
        "score": None,
    }
    fields.update(overrides)
    return SimpleNamespace(**fields)


def test_create_run_returns_the_new_id() -> None:
    session = FakeSession(execute_first=SimpleNamespace(id=7))

    assert Store(session)._create_exercise_run_sync(42, "biernik-1.2", 9, NOW) == 7

    sql = _sql(session.executed[0])
    assert sql.startswith("INSERT INTO exercise_runs") and "RETURNING exercise_runs.id" in sql
    assert session.committed == 1


def test_get_run_maps_the_answers_in_order() -> None:
    answers = [SimpleNamespace(gap_index=0, answer="Mecz", correct=True)]
    session = FakeSession(scalar_results=[_run_record()], scalars_results=[answers])

    run = Store(session)._get_exercise_run_sync(7, 42)

    assert run is not None
    assert run.exercise_id == "biernik-1.2"
    assert run.answers == (ExerciseAnswer(gap_index=0, answer="Mecz", correct=True),)


def test_get_run_of_another_user_is_none() -> None:
    assert Store(FakeSession(scalar_results=[None]))._get_exercise_run_sync(7, 43) is None


def test_add_answer_stores_a_row() -> None:
    session = FakeSession()

    Store(session)._add_exercise_answer_sync(7, 3, "Pizzę", True, NOW)

    (record,) = session.added
    assert isinstance(record, ExerciseAnswerRecord)
    assert (record.run_id, record.gap_index, record.answer, record.correct) == (7, 3, "Pizzę", True)
    assert session.committed == 1


def test_finish_run_only_touches_an_unfinished_run() -> None:
    session = FakeSession()

    Store(session)._finish_exercise_run_sync(7, 8, NOW)

    sql = _sql(session.executed[0])
    assert sql.startswith("UPDATE exercise_runs SET finished_at=")
    assert "exercise_runs.finished_at IS NULL" in sql


def test_finished_runs_are_listed_without_answers() -> None:
    session = FakeSession(scalars_results=[[_run_record(finished_at=NOW, score=8)]])

    (run,) = Store(session)._list_finished_exercise_runs_sync(42)

    assert (run.score, run.finished_at, run.answers) == (8, NOW, ())
