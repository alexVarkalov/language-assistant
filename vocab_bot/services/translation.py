from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

import httpx

from vocab_bot.config import Settings
from vocab_bot.persistence import PendingTranslation
from vocab_bot.repositories import CardRepository, PendingRepository
from vocab_bot.services.orientation import canonical_sides
from vocab_bot.translate import translate_text_options
from vocab_bot.word_csv import parse_word_csv


def _now() -> datetime:
    return datetime.now(tz=UTC)


@dataclass(frozen=True)
class CsvImportResult:
    added: int
    # Words the user already had a card for: the file's translation was folded into that card (if new),
    # its schedule untouched.
    existing: int
    # Rows that were not a word pair (see `word_csv.ParsedWords.skipped`).
    skipped: int


class TranslationService:
    def __init__(self, settings: Settings, pending_repo: PendingRepository, card_repo: CardRepository) -> None:
        self._settings = settings
        self._pending_repo = pending_repo
        self._card_repo = card_repo

    async def translate_and_store_pending(
        self, *, user_id: int, text: str, source_lang: str, target_lang: str, client: httpx.AsyncClient
    ) -> PendingTranslation:
        options = await translate_text_options(
            text=text,
            source_lang=source_lang,
            target_lang=target_lang,
            translator=self._settings.translator,
            deepl_api_key=self._settings.deepl_api_key,
            deepl_plan=self._settings.deepl_plan,
            client=client,
        )
        pending = PendingTranslation(
            id=uuid.uuid4().hex,
            user_id=user_id,
            source_lang=source_lang,
            target_lang=target_lang,
            source_text=text.strip(),
            target_text=options[0],
            target_options=tuple(options),
        )
        await self._pending_repo.add(pending)
        return pending

    async def save_pending_as_card(
        self, *, pending_id: str, user_id: int, option_index: int | None = None
    ) -> PendingTranslation | None:
        pending = await self._pending_repo.get(pending_id, user_id)
        if pending is None:
            return None
        selected_target = _select_target(pending, option_index)
        first_review = _now() + timedelta(minutes=self._settings.short_review_interval_minutes)
        # Store the card native-side-first regardless of which language the user typed, so saving a
        # word from either direction updates one card instead of creating a mirrored second one.
        sides = canonical_sides(
            source_lang=pending.source_lang,
            target_lang=pending.target_lang,
            source_text=pending.source_text,
            target_text=selected_target,
            native_lang=self._settings.native_lang,
        )
        await self._card_repo.upsert(
            user_id=pending.user_id,
            source_lang=sides.source_lang,
            target_lang=sides.target_lang,
            source_text=sides.source_text,
            target_text=sides.target_text,
            ease_factor=2.5,
            interval_days=0.0,
            repetition=0,
            next_review_at=first_review,
        )
        await self._pending_repo.delete(pending_id, pending.user_id)
        return PendingTranslation(
            id=pending.id,
            user_id=pending.user_id,
            source_lang=pending.source_lang,
            target_lang=pending.target_lang,
            source_text=pending.source_text,
            target_text=selected_target,
            target_options=pending.target_options,
        )

    async def import_csv(self, *, user_id: int, data: bytes) -> CsvImportResult:
        """
        Saves every word pair of a CSV file as a card, as if each had been typed and saved in the chat.
        Raises `word_csv.WordCsvError` when the file as a whole cannot be read.
        """
        parsed = parse_word_csv(data, self._settings.source_lang, self._settings.target_lang)
        first_review = _now() + timedelta(minutes=self._settings.short_review_interval_minutes)
        added = existing = 0
        for pair in parsed.pairs:
            sides = canonical_sides(
                source_lang=pair.source_lang,
                target_lang=pair.target_lang,
                source_text=pair.source_text,
                target_text=pair.target_text,
                native_lang=self._settings.native_lang,
            )
            card = {
                "user_id": user_id,
                "source_lang": sides.source_lang,
                "target_lang": sides.target_lang,
                "source_text": sides.source_text,
                "target_text": sides.target_text,
                "ease_factor": 2.5,
                "interval_days": 0.0,
                "repetition": 0,
                "next_review_at": first_review,
            }
            if await self._card_repo.insert_if_missing(**card):
                added += 1
            else:
                # Same as a chat save of a word the user already has: the translation joins the card.
                await self._card_repo.upsert(**card)
                existing += 1
        return CsvImportResult(added=added, existing=existing, skipped=parsed.skipped)

    async def dismiss_pending(self, *, pending_id: str, user_id: int) -> None:
        await self._pending_repo.delete(pending_id, user_id)


def _select_target(pending: PendingTranslation, option_index: int | None) -> str:
    if option_index is None:
        return pending.target_text
    if option_index < 0 or option_index >= len(pending.target_options):
        return pending.target_text
    return pending.target_options[option_index]
