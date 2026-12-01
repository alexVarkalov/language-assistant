from __future__ import annotations

from datetime import datetime

from vocab_bot.db import Database
from vocab_bot.persistence import Card, CardSchedule


class CardRepository:
    def __init__(self, db: Database) -> None:
        self._db = db

    async def upsert(
        self,
        *,
        user_id: int,
        source_lang: str,
        target_lang: str,
        source_text: str,
        target_text: str,
        ease_factor: float,
        interval_days: float,
        repetition: int,
        next_review_at: datetime,
    ) -> int:
        return await self._db.upsert_card(
            user_id=user_id,
            source_lang=source_lang,
            target_lang=target_lang,
            source_text=source_text,
            target_text=target_text,
            ease_factor=ease_factor,
            interval_days=interval_days,
            repetition=repetition,
            next_review_at=next_review_at,
        )

    async def insert_if_missing(
        self,
        *,
        user_id: int,
        source_lang: str,
        target_lang: str,
        source_text: str,
        target_text: str,
        ease_factor: float,
        interval_days: float,
        repetition: int,
        next_review_at: datetime,
        details: dict[str, str] | None = None,
        source_ref: str | None = None,
    ) -> bool:
        return await self._db.insert_card_if_missing(
            user_id=user_id,
            source_lang=source_lang,
            target_lang=target_lang,
            source_text=source_text,
            target_text=target_text,
            ease_factor=ease_factor,
            interval_days=interval_days,
            repetition=repetition,
            next_review_at=next_review_at,
            details=details,
            source_ref=source_ref,
        )

    async def list_for_user(self, *, user_id: int, source_lang: str, target_lang: str) -> list[Card]:
        return await self._db.list_cards_for_user(user_id, source_lang, target_lang)

    async def set_details(self, *, card_id: int, user_id: int, details: dict[str, str], source_ref: str | None) -> bool:
        return await self._db.set_card_details(card_id, user_id, details, source_ref)

    async def get(self, card_id: int, user_id: int) -> Card | None:
        return await self._db.get_card(card_id, user_id)

    async def list_due_for_user(self, user_id: int, limit: int = 50) -> list[Card]:
        return await self._db.list_due_cards_for_user(user_id, limit)

    async def count_due_for_user(self, user_id: int) -> int:
        return await self._db.count_due_cards_for_user(user_id)

    async def count_due_by_user(self) -> dict[int, int]:
        return await self._db.count_due_cards_by_user()

    async def set_known(self, *, card_id: int, user_id: int, known_at: datetime | None) -> bool:
        return await self._db.set_card_known(card_id, user_id, known_at)

    async def update_srs(
        self, *, card_id: int, user_id: int, schedule: CardSchedule, quality: int, reviewed_at: datetime
    ) -> None:
        """Apply a graded review; the store logs it to review_logs in the same transaction."""
        await self._db.update_card_srs(
            card_id=card_id, user_id=user_id, schedule=schedule, quality=quality, reviewed_at=reviewed_at
        )
