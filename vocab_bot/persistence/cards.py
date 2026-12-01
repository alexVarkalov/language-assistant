from __future__ import annotations

import asyncio
from datetime import UTC, datetime

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert as pg_insert

from vocab_bot.persistence.models import CardRecord, ReviewLogRecord
from vocab_bot.persistence.types import Card, CardSchedule
from vocab_bot.persistence.utils import to_card, utc_now
from vocab_bot.translations import merge_translations


class CardStore:
    async def upsert_card(
        self,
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
        return await asyncio.to_thread(
            self._upsert_card_sync,
            user_id,
            source_lang,
            target_lang,
            source_text,
            target_text,
            ease_factor,
            interval_days,
            repetition,
            next_review_at,
        )

    def _upsert_card_sync(
        self,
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
        with self._session_factory() as session:
            stmt = pg_insert(CardRecord).values(
                user_id=user_id,
                source_lang=source_lang,
                target_lang=target_lang,
                source_text=source_text,
                target_text=target_text,
                ease_factor=ease_factor,
                interval_days=interval_days,
                repetition=repetition,
                next_review_at=next_review_at.astimezone(UTC).replace(microsecond=0),
                awaiting_grade=False,  # legacy chat-review column, kept at its default
                created_at=utc_now(),
            )
            # Insert first, so two saves of the same word can never race into two rows.
            stmt = stmt.on_conflict_do_nothing(
                index_elements=["user_id", "source_lang", "target_lang", "source_text"],
            ).returning(CardRecord.id)
            inserted_id = session.scalar(stmt)
            if inserted_id is not None:
                session.commit()
                return int(inserted_id)

            # The word is already saved. It keeps the review schedule it earned; all this save can do
            # is add a translation the card does not have yet (see vocab_bot/translations.py).
            record = session.scalar(
                select(CardRecord)
                .where(
                    CardRecord.user_id == user_id,
                    CardRecord.source_lang == source_lang,
                    CardRecord.target_lang == target_lang,
                    CardRecord.source_text == source_text,
                )
                .with_for_update()
            )
            if record is None:
                msg = "failed to read card id after upsert"
                raise RuntimeError(msg)
            record.target_text = merge_translations(record.target_text, target_text)
            card_id = int(record.id)
            session.commit()
            return card_id

    async def insert_card_if_missing(
        self,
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
        return await asyncio.to_thread(
            self._insert_card_if_missing_sync,
            user_id,
            source_lang,
            target_lang,
            source_text,
            target_text,
            ease_factor,
            interval_days,
            repetition,
            next_review_at,
            details,
            source_ref,
        )

    def _insert_card_if_missing_sync(
        self,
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
        with self._session_factory() as session:
            stmt = pg_insert(CardRecord).values(
                user_id=user_id,
                source_lang=source_lang,
                target_lang=target_lang,
                source_text=source_text,
                target_text=target_text,
                ease_factor=ease_factor,
                interval_days=interval_days,
                repetition=repetition,
                next_review_at=next_review_at.astimezone(UTC).replace(microsecond=0),
                awaiting_grade=False,  # legacy chat-review column, kept at its default
                created_at=utc_now(),
                details=details or None,
                source_ref=source_ref,
            )
            stmt = stmt.on_conflict_do_nothing(
                index_elements=["user_id", "source_lang", "target_lang", "source_text"],
            ).returning(CardRecord.id)
            result = session.execute(stmt)
            inserted = result.first() is not None
            session.commit()
            return inserted

    async def list_cards_for_user(self, user_id: int, source_lang: str, target_lang: str) -> list[Card]:
        return await asyncio.to_thread(self._list_cards_for_user_sync, user_id, source_lang, target_lang)

    def _list_cards_for_user_sync(self, user_id: int, source_lang: str, target_lang: str) -> list[Card]:
        """All of a user's cards in one language pair, either orientation (for matching wordbank words)."""
        with self._session_factory() as session:
            langs = (source_lang, target_lang)
            rows = session.scalars(
                select(CardRecord).where(
                    CardRecord.user_id == user_id,
                    CardRecord.source_lang.in_(langs),
                    CardRecord.target_lang.in_(langs),
                )
            ).all()
            return [to_card(record) for record in rows]

    async def set_card_details(
        self, card_id: int, user_id: int, details: dict[str, str], source_ref: str | None
    ) -> bool:
        return await asyncio.to_thread(self._set_card_details_sync, card_id, user_id, details, source_ref)

    def _set_card_details_sync(
        self, card_id: int, user_id: int, details: dict[str, str], source_ref: str | None
    ) -> bool:
        """
        Give an existing card wordbank details. Only the two details columns change: the card's texts and
        its whole schedule (SM-2 and FSRS state) stay as they are. A card that already has details keeps
        them. False if nothing changed.
        """
        with self._session_factory() as session:
            record = session.scalar(select(CardRecord).where(CardRecord.id == card_id, CardRecord.user_id == user_id))
            if record is None or record.details:
                return False
            record.details = details
            record.source_ref = source_ref
            session.commit()
            return True

    async def get_card(self, card_id: int, user_id: int) -> Card | None:
        return await asyncio.to_thread(self._get_card_sync, card_id, user_id)

    def _get_card_sync(self, card_id: int, user_id: int) -> Card | None:
        with self._session_factory() as session:
            record = session.scalar(select(CardRecord).where(CardRecord.id == card_id, CardRecord.user_id == user_id))
            return to_card(record) if record is not None else None

    async def list_due_cards_for_user(self, user_id: int, limit: int = 50) -> list[Card]:
        return await asyncio.to_thread(self._list_due_cards_for_user_sync, user_id, limit)

    def _list_due_cards_for_user_sync(self, user_id: int, limit: int) -> list[Card]:
        with self._session_factory() as session:
            rows = session.scalars(
                select(CardRecord)
                .where(
                    CardRecord.user_id == user_id,
                    CardRecord.next_review_at <= utc_now(),
                    CardRecord.known_at.is_(None),
                )
                .order_by(CardRecord.next_review_at.asc())
                .limit(limit)
            ).all()
            return [to_card(record) for record in rows]

    async def count_due_cards_for_user(self, user_id: int) -> int:
        return await asyncio.to_thread(self._count_due_cards_for_user_sync, user_id)

    def _count_due_cards_for_user_sync(self, user_id: int) -> int:
        with self._session_factory() as session:
            count = session.scalar(
                select(func.count())
                .select_from(CardRecord)
                .where(
                    CardRecord.user_id == user_id,
                    CardRecord.next_review_at <= utc_now(),
                    CardRecord.known_at.is_(None),
                )
            )
            return int(count or 0)

    async def update_card_srs(
        self, card_id: int, user_id: int, schedule: CardSchedule, quality: int, reviewed_at: datetime
    ) -> None:
        await asyncio.to_thread(self._update_card_srs_sync, card_id, user_id, schedule, quality, reviewed_at)

    def _update_card_srs_sync(
        self, card_id: int, user_id: int, schedule: CardSchedule, quality: int, reviewed_at: datetime
    ) -> None:
        """Store a graded review: the card's new schedule and its review_logs row, in one transaction."""
        next_review_at = schedule.next_review_at.astimezone(UTC).replace(microsecond=0)
        with self._session_factory() as session:
            record = session.scalar(select(CardRecord).where(CardRecord.id == card_id, CardRecord.user_id == user_id))
            if record is None:
                return
            session.add(
                ReviewLogRecord(
                    card_id=card_id,
                    user_id=user_id,
                    quality=quality,
                    reviewed_at=reviewed_at.astimezone(UTC).replace(microsecond=0),
                    due_at=record.next_review_at,
                    ease_factor_before=record.ease_factor,
                    interval_days_before=record.interval_days,
                    repetition_before=record.repetition,
                    interval_days_after=schedule.interval_days,
                    next_review_at=next_review_at,
                )
            )
            record.ease_factor = schedule.ease_factor
            record.interval_days = schedule.interval_days
            record.repetition = schedule.repetition
            record.next_review_at = next_review_at
            record.last_reviewed_at = schedule.last_reviewed_at.astimezone(UTC).replace(microsecond=0)
            record.stability = schedule.stability
            record.difficulty = schedule.difficulty
            record.fsrs_state = schedule.fsrs_state
            record.fsrs_step = schedule.fsrs_step
            session.commit()

    async def set_card_known(self, card_id: int, user_id: int, known_at: datetime | None) -> bool:
        return await asyncio.to_thread(self._set_card_known_sync, card_id, user_id, known_at)

    def _set_card_known_sync(self, card_id: int, user_id: int, known_at: datetime | None) -> bool:
        """Mark a card as known (`known_at` set) or back to learning (None). False if the card is not the user's."""
        with self._session_factory() as session:
            record = session.scalar(select(CardRecord).where(CardRecord.id == card_id, CardRecord.user_id == user_id))
            if record is None:
                return False
            record.known_at = known_at.astimezone(UTC).replace(microsecond=0) if known_at is not None else None
            session.commit()
            return True

    async def count_due_cards_by_user(self) -> dict[int, int]:
        return await asyncio.to_thread(self._count_due_cards_by_user_sync)

    def _count_due_cards_by_user_sync(self) -> dict[int, int]:
        with self._session_factory() as session:
            rows = session.execute(
                select(CardRecord.user_id, func.count())
                .where(CardRecord.next_review_at <= utc_now(), CardRecord.known_at.is_(None))
                .group_by(CardRecord.user_id)
            ).all()
            return {int(user_id): int(count) for user_id, count in rows}
