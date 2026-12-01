from __future__ import annotations

from datetime import UTC, datetime
from unittest.mock import AsyncMock

import pytest

from vocab_bot.persistence import CardSchedule
from vocab_bot.repositories.cards import CardRepository


@pytest.mark.asyncio
async def test_card_repository_forwards_upsert_to_db() -> None:
    db = AsyncMock()
    db.upsert_card.return_value = 99
    repo = CardRepository(db)
    when = datetime(2026, 1, 1, tzinfo=UTC)

    card_id = await repo.upsert(
        user_id=1,
        source_lang="EN",
        target_lang="RU",
        source_text="hello",
        target_text="privet",
        ease_factor=2.5,
        interval_days=0.0,
        repetition=0,
        next_review_at=when,
    )

    assert card_id == 99
    db.upsert_card.assert_awaited_once()


@pytest.mark.asyncio
async def test_card_repository_forwards_insert_if_missing_to_db() -> None:
    db = AsyncMock()
    db.insert_card_if_missing.return_value = True
    repo = CardRepository(db)
    when = datetime(2026, 1, 1, tzinfo=UTC)

    inserted = await repo.insert_if_missing(
        user_id=1,
        source_lang="RU",
        target_lang="PL",
        source_text="кот",
        target_text="kot",
        ease_factor=2.5,
        interval_days=0.0,
        repetition=0,
        next_review_at=when,
    )

    assert inserted is True
    db.insert_card_if_missing.assert_awaited_once()


@pytest.mark.asyncio
async def test_card_repository_get() -> None:
    db = AsyncMock()
    db.get_card.return_value = object()
    repo = CardRepository(db)

    await repo.get(10, 20)

    db.get_card.assert_awaited_once_with(10, 20)


@pytest.mark.asyncio
async def test_card_repository_per_user_due_queue() -> None:
    db = AsyncMock()
    db.list_due_cards_for_user.return_value = [object()]
    db.count_due_cards_for_user.return_value = 4
    repo = CardRepository(db)

    cards = await repo.list_due_for_user(20, limit=7)
    count = await repo.count_due_for_user(20)

    assert len(cards) == 1
    assert count == 4
    db.list_due_cards_for_user.assert_awaited_once_with(20, 7)
    db.count_due_cards_for_user.assert_awaited_once_with(20)


@pytest.mark.asyncio
async def test_card_repository_count_due_by_user_forwards() -> None:
    db = AsyncMock()
    db.count_due_cards_by_user.return_value = {1: 2}

    assert await CardRepository(db).count_due_by_user() == {1: 2}


@pytest.mark.asyncio
async def test_card_repository_set_known_forwards() -> None:
    db = AsyncMock()
    db.set_card_known.return_value = True
    repo = CardRepository(db)
    when = datetime(2026, 1, 1, tzinfo=UTC)

    assert await repo.set_known(card_id=5, user_id=7, known_at=when) is True

    db.set_card_known.assert_awaited_once_with(5, 7, when)


@pytest.mark.asyncio
async def test_card_repository_update_srs_forwards_the_review() -> None:
    db = AsyncMock()
    repo = CardRepository(db)
    when = datetime(2026, 1, 5, tzinfo=UTC)
    reviewed = datetime(2026, 1, 1, tzinfo=UTC)

    schedule = CardSchedule(when, 2.6, 4.0, 3, reviewed)

    await repo.update_srs(card_id=5, user_id=7, schedule=schedule, quality=3, reviewed_at=reviewed)

    db.update_card_srs.assert_awaited_once_with(
        card_id=5, user_id=7, schedule=schedule, quality=3, reviewed_at=reviewed
    )


@pytest.mark.asyncio
async def test_card_repository_wordbank_details_methods_forward() -> None:
    db = AsyncMock()
    db.list_cards_for_user.return_value = []
    db.set_card_details.return_value = True
    repo = CardRepository(db)

    assert await repo.list_for_user(user_id=1, source_lang="RU", target_lang="DE") == []
    assert await repo.set_details(card_id=5, user_id=1, details={"grammar": "die Äpfel"}, source_ref="goethe:Apfel")

    db.list_cards_for_user.assert_awaited_once_with(1, "RU", "DE")
    db.set_card_details.assert_awaited_once_with(5, 1, {"grammar": "die Äpfel"}, "goethe:Apfel")
