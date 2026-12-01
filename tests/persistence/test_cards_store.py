from __future__ import annotations

from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import pytest

from tests.persistence.fakes import FakeInsert, FakeSession, FakeSessionFactory
from vocab_bot.persistence.cards import CardStore
from vocab_bot.persistence.models import ReviewLogRecord
from vocab_bot.persistence.types import CardSchedule


class CardsDb(CardStore):
    def __init__(self, session: FakeSession):
        self._session_factory = FakeSessionFactory(session)


def _patch_statements(monkeypatch: pytest.MonkeyPatch, insert: FakeInsert) -> None:
    monkeypatch.setattr("vocab_bot.persistence.cards.pg_insert", lambda _model: insert)
    monkeypatch.setattr(
        "vocab_bot.persistence.cards.select",
        lambda *_a, **_k: SimpleNamespace(where=lambda *_a2, **_k2: SimpleNamespace(with_for_update=lambda: object())),
    )


WHEN = datetime(2026, 1, 1, 10, 0, tzinfo=UTC)


def test_upsert_card_sync_inserts_a_word_the_user_does_not_have(monkeypatch: pytest.MonkeyPatch) -> None:
    session = FakeSession(scalar_results=[99])
    db = CardsDb(session)
    _patch_statements(monkeypatch, FakeInsert())

    card_id = db._upsert_card_sync(1, "RU", "PL", "тапочки", "pantofle", 2.5, 0.0, 0, WHEN)

    assert card_id == 99
    assert session.committed == 1


def test_upsert_card_sync_adds_a_translation_to_a_card_the_user_already_has(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    existing = SimpleNamespace(id=42, target_text="kapcie (l.mn.)", ease_factor=2.7, interval_days=30.0, repetition=7)
    # First scalar() is the insert: None means the row was already there. Second is the row itself.
    session = FakeSession(scalar_results=[None, existing])
    db = CardsDb(session)
    _patch_statements(monkeypatch, FakeInsert())

    card_id = db._upsert_card_sync(1, "RU", "PL", "тапочки", "pantofle", 2.5, 0.0, 0, WHEN)

    assert card_id == 42
    assert existing.target_text == "kapcie (l.mn.); pantofle"
    # Everything the card earned is left alone.
    assert (existing.ease_factor, existing.interval_days, existing.repetition) == (2.7, 30.0, 7)
    assert session.committed == 1


def test_upsert_card_sync_does_not_duplicate_a_translation_the_card_has(monkeypatch: pytest.MonkeyPatch) -> None:
    existing = SimpleNamespace(id=42, target_text="kapcie (l.mn.)")
    session = FakeSession(scalar_results=[None, existing])
    db = CardsDb(session)
    _patch_statements(monkeypatch, FakeInsert())

    db._upsert_card_sync(1, "RU", "PL", "тапочки", "kapcie", 2.5, 0.0, 0, WHEN)

    assert existing.target_text == "kapcie (l.mn.)"


def test_upsert_card_sync_raises_when_the_conflicting_card_cannot_be_read(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    session = FakeSession(scalar_results=[None, None])
    db = CardsDb(session)
    _patch_statements(monkeypatch, FakeInsert())

    with pytest.raises(RuntimeError, match="failed to read card id after upsert"):
        db._upsert_card_sync(1, "EN", "RU", "hello", "privet", 2.5, 1.0, 1, WHEN)


def test_insert_card_if_missing_sync_inserted(monkeypatch: pytest.MonkeyPatch) -> None:
    session = FakeSession(execute_rowcount=1)
    db = CardsDb(session)
    monkeypatch.setattr("vocab_bot.persistence.cards.pg_insert", lambda _model: FakeInsert())

    when = datetime(2026, 1, 1, 10, 0, tzinfo=UTC)
    inserted = db._insert_card_if_missing_sync(1, "RU", "PL", "кот", "kot", 2.5, 0.0, 0, when)

    assert inserted is True
    assert session.committed == 1


def test_insert_card_if_missing_sync_already_exists(monkeypatch: pytest.MonkeyPatch) -> None:
    session = FakeSession(execute_rowcount=0)
    db = CardsDb(session)
    monkeypatch.setattr("vocab_bot.persistence.cards.pg_insert", lambda _model: FakeInsert())

    when = datetime(2026, 1, 1, 10, 0, tzinfo=UTC)
    inserted = db._insert_card_if_missing_sync(1, "RU", "PL", "кот", "kot", 2.5, 0.0, 0, when)

    assert inserted is False


def test_get_card_sync_none(monkeypatch: pytest.MonkeyPatch) -> None:
    session = FakeSession(scalar_results=[None])
    db = CardsDb(session)
    monkeypatch.setattr("vocab_bot.persistence.cards.to_card", lambda r: r)

    assert db._get_card_sync(1, 2) is None


def test_get_card_sync_some(monkeypatch: pytest.MonkeyPatch) -> None:
    record = SimpleNamespace(id=1)
    session = FakeSession(scalar_results=[record])
    db = CardsDb(session)
    monkeypatch.setattr("vocab_bot.persistence.cards.to_card", lambda r: r)

    assert db._get_card_sync(1, 2) == record


def test_list_due_cards_for_user_sync(monkeypatch: pytest.MonkeyPatch) -> None:
    r1 = SimpleNamespace(id=1)
    r2 = SimpleNamespace(id=2)
    session = FakeSession(scalars_results=[[r1, r2]])
    db = CardsDb(session)
    monkeypatch.setattr(
        "vocab_bot.persistence.cards.select",
        lambda *_a, **_k: SimpleNamespace(
            where=lambda *_a2, **_k2: SimpleNamespace(
                order_by=lambda *_a3, **_k3: SimpleNamespace(limit=lambda *_a4, **_k4: object())
            )
        ),
    )
    monkeypatch.setattr("vocab_bot.persistence.cards.to_card", lambda r: r)
    monkeypatch.setattr("vocab_bot.persistence.cards.utc_now", lambda: datetime(2026, 1, 1, tzinfo=UTC))

    assert db._list_due_cards_for_user_sync(user_id=7, limit=10) == [r1, r2]


def test_count_due_cards_for_user_sync(monkeypatch: pytest.MonkeyPatch) -> None:
    session = FakeSession(scalar_results=[3])
    db = CardsDb(session)
    monkeypatch.setattr(
        "vocab_bot.persistence.cards.select",
        lambda *_a, **_k: SimpleNamespace(
            select_from=lambda *_a2, **_k2: SimpleNamespace(where=lambda *_a3, **_k3: object())
        ),
    )
    monkeypatch.setattr("vocab_bot.persistence.cards.utc_now", lambda: datetime(2026, 1, 1, tzinfo=UTC))

    assert db._count_due_cards_for_user_sync(user_id=7) == 3


def test_count_due_cards_for_user_sync_none_is_zero(monkeypatch: pytest.MonkeyPatch) -> None:
    session = FakeSession(scalar_results=[None])
    db = CardsDb(session)
    monkeypatch.setattr(
        "vocab_bot.persistence.cards.select",
        lambda *_a, **_k: SimpleNamespace(
            select_from=lambda *_a2, **_k2: SimpleNamespace(where=lambda *_a3, **_k3: object())
        ),
    )
    monkeypatch.setattr("vocab_bot.persistence.cards.utc_now", lambda: datetime(2026, 1, 1, tzinfo=UTC))

    assert db._count_due_cards_for_user_sync(user_id=7) == 0


def test_update_card_srs_sync_updates_fields_and_logs_the_review() -> None:
    due = datetime(2026, 1, 1, tzinfo=UTC)
    record = SimpleNamespace(ease_factor=2.5, interval_days=1.0, repetition=1, next_review_at=due)
    session = FakeSession(scalar_results=[record])
    db = CardsDb(session)

    when = datetime(2026, 1, 5, 12, 0, tzinfo=UTC) + timedelta(microseconds=7)
    reviewed = datetime(2026, 1, 2, 12, 0, 0, 500, tzinfo=UTC)
    schedule = CardSchedule(
        next_review_at=when,
        ease_factor=2.7,
        interval_days=3.0,
        repetition=2,
        last_reviewed_at=reviewed,
        stability=3.2,
        difficulty=4.5,
        fsrs_state=2,
        fsrs_step=None,
    )
    db._update_card_srs_sync(1, 2, schedule, 3, reviewed)

    assert (record.ease_factor, record.interval_days, record.repetition) == (2.7, 3.0, 2)
    assert record.next_review_at == datetime(2026, 1, 5, 12, 0, tzinfo=UTC)
    assert (record.stability, record.difficulty, record.fsrs_state, record.fsrs_step) == (3.2, 4.5, 2, None)
    assert record.last_reviewed_at == datetime(2026, 1, 2, 12, 0, tzinfo=UTC)
    (log,) = session.added
    assert isinstance(log, ReviewLogRecord)
    # The log keeps the card as it was shown, and what the grade made of it.
    assert (log.card_id, log.user_id, log.quality) == (1, 2, 3)
    assert log.reviewed_at == datetime(2026, 1, 2, 12, 0, tzinfo=UTC)
    assert (log.due_at, log.ease_factor_before, log.interval_days_before, log.repetition_before) == (due, 2.5, 1.0, 1)
    assert (log.interval_days_after, log.next_review_at) == (3.0, datetime(2026, 1, 5, 12, 0, tzinfo=UTC))
    assert session.committed == 1


def test_update_card_srs_sync_missing_card_logs_nothing() -> None:
    session = FakeSession(scalar_results=[None])
    db = CardsDb(session)

    db._update_card_srs_sync(1, 2, CardSchedule(WHEN, 2.7, 3.0, 2, WHEN), 3, WHEN)

    assert session.added == []
    assert session.committed == 0


def test_count_due_cards_by_user_sync(monkeypatch: pytest.MonkeyPatch) -> None:
    session = FakeSession()
    session.execute = lambda _stmt: SimpleNamespace(all=lambda: [(7, 3), (8, 1)])  # type: ignore[method-assign]
    db = CardsDb(session)
    monkeypatch.setattr(
        "vocab_bot.persistence.cards.select",
        lambda *_a, **_k: SimpleNamespace(where=lambda *_a2, **_k2: SimpleNamespace(group_by=lambda *_a3: object())),
    )
    monkeypatch.setattr("vocab_bot.persistence.cards.utc_now", lambda: datetime(2026, 1, 1, tzinfo=UTC))

    assert db._count_due_cards_by_user_sync() == {7: 3, 8: 1}


def test_set_card_known_sync_marks_the_card_known() -> None:
    record = SimpleNamespace(known_at=None)
    session = FakeSession(scalar_results=[record])
    db = CardsDb(session)

    assert db._set_card_known_sync(1, 2, datetime(2026, 1, 2, 12, 0, 0, 500, tzinfo=UTC)) is True

    assert record.known_at == datetime(2026, 1, 2, 12, 0, tzinfo=UTC)
    assert session.committed == 1


def test_set_card_known_sync_none_puts_the_card_back_into_learning() -> None:
    record = SimpleNamespace(known_at=WHEN)
    session = FakeSession(scalar_results=[record])
    db = CardsDb(session)

    assert db._set_card_known_sync(1, 2, None) is True

    assert record.known_at is None
    assert session.committed == 1


def test_set_card_known_sync_missing_card() -> None:
    session = FakeSession(scalar_results=[None])
    db = CardsDb(session)

    assert db._set_card_known_sync(1, 2, WHEN) is False
    assert session.committed == 0


def test_set_card_details_sync_fills_only_the_details_columns() -> None:
    record = SimpleNamespace(details=None, source_ref=None, repetition=4, stability=12.5, target_text="Apfel")
    session = FakeSession(scalar_results=[record])
    db = CardsDb(session)

    assert db._set_card_details_sync(1, 2, {"grammar": "die Äpfel"}, "goethe:Apfel") is True

    assert record.details == {"grammar": "die Äpfel"}
    assert record.source_ref == "goethe:Apfel"
    assert (record.repetition, record.stability, record.target_text) == (4, 12.5, "Apfel")
    assert session.committed == 1


def test_set_card_details_sync_keeps_existing_details() -> None:
    record = SimpleNamespace(details={"grammar": "old"}, source_ref="goethe:x")
    session = FakeSession(scalar_results=[record])
    db = CardsDb(session)

    assert db._set_card_details_sync(1, 2, {"grammar": "new"}, "goethe:y") is False

    assert record.details == {"grammar": "old"}
    assert session.committed == 0


def test_set_card_details_sync_missing_card() -> None:
    session = FakeSession(scalar_results=[None])
    db = CardsDb(session)

    assert db._set_card_details_sync(1, 2, {"grammar": "x"}, None) is False
