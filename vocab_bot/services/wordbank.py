from __future__ import annotations

from collections.abc import Collection
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from vocab_bot.config import Settings
from vocab_bot.repositories import CardRepository
from vocab_bot.services.orientation import canonical_sides
from vocab_bot.translations import same_word_key, split_translations
from vocab_bot.wordbank import Section, Topic, find_topic


@dataclass(frozen=True)
class WordbankAddResult:
    topic_title: str
    added: int
    skipped: int
    # Words the user already had as a card: the card got the word's details (grammar, example) instead of a
    # duplicate. Counted in `skipped` too, since nothing new was added for them.
    enriched: int = 0
    # Words whose Russian side is already another card's (cards are keyed by it): the word was added to that
    # card as a further accepted answer ("магазин": der Laden; das Geschäft). Also counted in `skipped`.
    folded: int = 0


class WordbankService:
    def __init__(self, sections: tuple[Section, ...], card_repo: CardRepository, settings: Settings) -> None:
        self._sections = sections
        self._card_repo = card_repo
        self._settings = settings

    def list_sections(self) -> tuple[Section, ...]:
        return self._sections

    def get_topic(self, topic_number: int) -> tuple[Section, Topic] | None:
        return find_topic(self._sections, topic_number)

    def _foreign_lang(self) -> str | None:
        """Every wordbank is Russian -> the deployment's other language; None if the pair has no Russian side."""
        if self._settings.source_lang == "RU" and self._settings.target_lang != "RU":
            return self._settings.target_lang
        if self._settings.target_lang == "RU" and self._settings.source_lang != "RU":
            return self._settings.source_lang
        return None

    async def topic_progress(self, *, user_id: int) -> dict[int, int]:
        """
        How many words of each topic the user already has as cards, by topic number (topics with none are
        left out). Matched on the foreign word (`same_word_key`), so a word typed in the chat counts too.
        """
        foreign_lang = self._foreign_lang()
        if foreign_lang is None:
            return {}
        existing = await self._existing_by_foreign_word(user_id, foreign_lang)
        if not existing:
            return {}
        progress: dict[int, int] = {}
        for section in self._sections:
            for topic in section.topics:
                have = sum(1 for word in topic.words if same_word_key(word.foreign) in existing)
                if have:
                    progress[topic.number] = have
        return progress

    async def words_in_cards(self, *, user_id: int, topic: Topic) -> list[bool]:
        """For each word of the topic, in order: whether the user already has it as a card (as `topic_progress`)."""
        foreign_lang = self._foreign_lang()
        if foreign_lang is None:
            return [False] * len(topic.words)
        existing = await self._existing_by_foreign_word(user_id, foreign_lang)
        return [same_word_key(word.foreign) in existing for word in topic.words]

    async def _existing_by_foreign_word(self, user_id: int, foreign_lang: str) -> dict[str, int]:
        """The user's cards in this pair, keyed by each foreign-side translation (see `same_word_key`)."""
        cards = await self._card_repo.list_for_user(
            user_id=user_id, source_lang=self._settings.source_lang, target_lang=self._settings.target_lang
        )
        index: dict[str, int] = {}
        for card in cards:
            foreign = card.target_text if card.target_lang == foreign_lang else card.source_text
            for translation in split_translations(foreign):
                index.setdefault(same_word_key(translation), card.id)
        return index

    async def add_topic_words(
        self, *, user_id: int, topic_number: int, words: Collection[str] | None = None
    ) -> WordbankAddResult | None:
        """
        Adds the topic's words as cards: all of them (the chat's "Add all"), or only those whose foreign side is
        in `words` (the app, where the user ticks words). `skipped` counts within what was asked for.
        """
        found = find_topic(self._sections, topic_number)
        if found is None:
            return None
        _, topic = found
        chosen = topic.words if words is None else tuple(word for word in topic.words if word.foreign in words)

        # Every wordbank is Russian -> this deployment's other language (the file deployed with it); map it
        # onto whichever configured side is Russian.
        foreign_lang = self._foreign_lang()
        if foreign_lang is None:
            return WordbankAddResult(topic_title=topic.title, added=0, skipped=len(chosen))
        if self._settings.source_lang == "RU":
            pairs = [(word, word.ru, word.foreign) for word in chosen]
        else:
            pairs = [(word, word.foreign, word.ru) for word in chosen]

        # Only words with details can enrich anything; skip the lookup for plain wordbanks.
        existing = (
            await self._existing_by_foreign_word(user_id, foreign_lang) if any(word.details for word in chosen) else {}
        )
        first_review = datetime.now(tz=UTC) + timedelta(minutes=self._settings.short_review_interval_minutes)
        added = enriched = folded = 0
        handled: set[str] = set()  # words already dealt with in this topic
        for word, source_text, target_text in pairs:
            details = word.details.to_json() if word.details else None
            key = same_word_key(word.foreign)
            if details and key in handled:
                continue  # the same word twice in one topic: one card
            handled.add(key)
            card_id = existing.get(key) if details else None
            if card_id is not None:
                # The user already learns this word (typed in the chat or from another wordbank): give that
                # card the grammar and example rather than adding a second card. Its schedule is untouched.
                if await self._card_repo.set_details(
                    card_id=card_id, user_id=user_id, details=details, source_ref=word.ref
                ):
                    enriched += 1
                continue
            # Same canonical orientation the chat save path uses, so a topic word and the same word
            # typed by hand are one card.
            sides = canonical_sides(
                source_lang=self._settings.source_lang,
                target_lang=self._settings.target_lang,
                source_text=source_text,
                target_text=target_text,
                native_lang=self._settings.native_lang,
            )
            inserted = await self._card_repo.insert_if_missing(
                user_id=user_id,
                source_lang=sides.source_lang,
                target_lang=sides.target_lang,
                source_text=sides.source_text,
                target_text=sides.target_text,
                ease_factor=2.5,
                interval_days=0.0,
                repetition=0,
                next_review_at=first_review,
                details=details,
                source_ref=word.ref,
            )
            if inserted:
                added += 1
            elif details:
                # The Russian side belongs to a card for another foreign word (e.g. from the topic
                # dictionary). Rather than losing this word, add it to that card as a further accepted answer,
                # as a chat save does; the card keeps its schedule (upsert only merges translations).
                await self._card_repo.upsert(
                    user_id=user_id,
                    source_lang=sides.source_lang,
                    target_lang=sides.target_lang,
                    source_text=sides.source_text,
                    target_text=sides.target_text,
                    ease_factor=2.5,
                    interval_days=0.0,
                    repetition=0,
                    next_review_at=first_review,
                )
                folded += 1

        return WordbankAddResult(
            topic_title=topic.title,
            added=added,
            skipped=len(chosen) - added,
            enriched=enriched,
            folded=folded,
        )
