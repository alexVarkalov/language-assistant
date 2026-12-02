from __future__ import annotations

from dataclasses import replace
from datetime import UTC, datetime
from unittest.mock import AsyncMock

import pytest

from vocab_bot.config import Settings
from vocab_bot.persistence import Card
from vocab_bot.services.wordbank import WordbankService
from vocab_bot.wordbank import Section, Topic, WordDetails, WordEntry


def _settings(source_lang: str = "RU", target_lang: str = "PL", *, native_lang: str | None = None) -> Settings:
    return Settings(
        bot_token="token",
        deepl_api_key="key",
        deepl_plan="free",
        translator="deepl",
        source_lang=source_lang,
        target_lang=target_lang,
        database_url="postgresql+psycopg://postgres:postgres@localhost:5432/language_assistant",
        due_poll_interval=45,
        short_review_interval_minutes=10,
        admin_user_ids=frozenset(),
        wordbank_path="data/ru_pl_dictionary.json",
        native_lang=native_lang,
    )


def _sections() -> tuple[Section, ...]:
    return (
        Section(
            title="основные понятия | часть 1",
            topics=(
                Topic(
                    number=1,
                    title="Местоимения",
                    words=(WordEntry(ru="я", foreign="ja", ipa="[ja]"), WordEntry(ru="ты", foreign="ty", ipa="[tɨ]")),
                ),
            ),
        ),
    )


def test_list_sections_and_get_topic() -> None:
    sections = _sections()
    service = WordbankService(sections, AsyncMock(), _settings())

    assert service.list_sections() == sections
    found = service.get_topic(1)
    assert found is not None
    assert found[1].title == "Местоимения"
    assert service.get_topic(999) is None


@pytest.mark.asyncio
async def test_add_topic_words_missing_topic_returns_none() -> None:
    service = WordbankService(_sections(), AsyncMock(), _settings())

    result = await service.add_topic_words(user_id=1, topic_number=999)

    assert result is None


@pytest.mark.asyncio
async def test_add_topic_words_counts_added_and_skipped() -> None:
    card_repo = AsyncMock()
    card_repo.insert_if_missing.side_effect = [True, False]
    service = WordbankService(_sections(), card_repo, _settings())

    result = await service.add_topic_words(user_id=1, topic_number=1)

    assert result is not None
    assert result.topic_title == "Местоимения"
    assert result.added == 1
    assert result.skipped == 1
    assert card_repo.insert_if_missing.await_count == 2

    first_call_kwargs = card_repo.insert_if_missing.await_args_list[0].kwargs
    assert first_call_kwargs["source_lang"] == "RU"
    assert first_call_kwargs["target_lang"] == "PL"
    assert first_call_kwargs["source_text"] == "я"
    assert first_call_kwargs["target_text"] == "ja"


@pytest.mark.asyncio
async def test_add_topic_words_adds_only_the_chosen_words() -> None:
    card_repo = AsyncMock()
    card_repo.insert_if_missing.return_value = True
    service = WordbankService(_sections(), card_repo, _settings())

    result = await service.add_topic_words(user_id=1, topic_number=1, words={"ty", "nie-ma"})

    assert result is not None
    assert (result.added, result.skipped) == (1, 0)
    (insert,) = card_repo.insert_if_missing.await_args_list
    assert insert.kwargs["target_text"] == "ty"


@pytest.mark.asyncio
async def test_words_in_cards_flags_each_word_of_the_topic() -> None:
    card_repo = AsyncMock()
    card_repo.list_for_user.return_value = [replace(_card(1, "ты", "ty (неформально)"), target_lang="PL")]
    service = WordbankService(_sections(), card_repo, _settings())
    found = service.get_topic(1)
    assert found is not None

    assert await service.words_in_cards(user_id=1, topic=found[1]) == [False, True]
    assert await WordbankService(_sections(), card_repo, _settings("EN", "PL")).words_in_cards(
        user_id=1, topic=found[1]
    ) == [False, False]


@pytest.mark.asyncio
async def test_add_topic_words_maps_direction_when_pair_is_reversed() -> None:
    card_repo = AsyncMock()
    card_repo.insert_if_missing.return_value = True
    service = WordbankService(_sections(), card_repo, _settings(source_lang="PL", target_lang="RU"))

    result = await service.add_topic_words(user_id=1, topic_number=1)

    assert result is not None
    assert result.added == 2
    first_call_kwargs = card_repo.insert_if_missing.await_args_list[0].kwargs
    assert first_call_kwargs["source_lang"] == "PL"
    assert first_call_kwargs["target_lang"] == "RU"
    assert first_call_kwargs["source_text"] == "ja"
    assert first_call_kwargs["target_text"] == "я"


@pytest.mark.asyncio
async def test_add_topic_words_skips_all_for_a_pair_without_russian() -> None:
    card_repo = AsyncMock()
    service = WordbankService(_sections(), card_repo, _settings(source_lang="EN", target_lang="PL"))

    result = await service.add_topic_words(user_id=1, topic_number=1)

    assert result is not None
    assert result.added == 0
    assert result.skipped == 2
    card_repo.insert_if_missing.assert_not_awaited()


@pytest.mark.asyncio
async def test_add_topic_words_stores_cards_native_side_first() -> None:
    card_repo = AsyncMock()
    card_repo.insert_if_missing.return_value = True
    # A deployment configured PL->RU still files the cards RU-first, matching the chat save path.
    settings = _settings(source_lang="PL", target_lang="RU", native_lang="RU")
    service = WordbankService(_sections(), card_repo, settings)

    await service.add_topic_words(user_id=1, topic_number=1)

    kwargs = card_repo.insert_if_missing.await_args_list[0].kwargs
    assert (kwargs["source_lang"], kwargs["source_text"]) == ("RU", "я")
    assert (kwargs["target_lang"], kwargs["target_text"]) == ("PL", "ja")


@pytest.mark.asyncio
@pytest.mark.parametrize("foreign_lang", ["EN", "DE"])
async def test_add_topic_words_works_for_any_russian_pair(foreign_lang: str) -> None:
    card_repo = AsyncMock()
    card_repo.insert_if_missing.return_value = True
    service = WordbankService(_sections(), card_repo, _settings(source_lang="RU", target_lang=foreign_lang))

    result = await service.add_topic_words(user_id=1, topic_number=1)

    assert result is not None
    assert result.added == 2
    kwargs = card_repo.insert_if_missing.await_args_list[0].kwargs
    assert (kwargs["source_lang"], kwargs["source_text"], kwargs["target_lang"]) == ("RU", "я", foreign_lang)


def _goethe_sections() -> tuple[Section, ...]:
    apple = WordDetails(article="der", grammar="die Äpfel", example="Ein Apfel, bitte.", level="A1")
    annoy = WordDetails(grammar="ärgert · ärgerte · hat geärgert", level="A2")
    return (
        Section(
            title="Еда",
            book="Goethe A1",
            topics=(
                Topic(
                    number=10001,
                    title="Еда",
                    words=(
                        WordEntry(ru="яблоко", foreign="der Apfel", details=apple, ref="goethe:Apfel"),
                        WordEntry(ru="злиться", foreign="sich ärgern", details=annoy, ref="goethe:ärgern"),
                        WordEntry(ru="яблочко", foreign="der Apfel", details=apple, ref="goethe:Apfel"),
                    ),
                ),
            ),
        ),
    )


def _card(card_id: int, ru: str, de: str) -> Card:
    return Card(
        id=card_id,
        user_id=1,
        source_text=ru,
        target_text=de,
        source_lang="RU",
        target_lang="DE",
        ease_factor=2.5,
        interval_days=12.0,
        repetition=4,
        next_review_at=datetime(2026, 12, 20, tzinfo=UTC),
    )


@pytest.mark.asyncio
async def test_add_topic_words_enriches_a_card_the_user_already_has_instead_of_duplicating_it() -> None:
    repo = AsyncMock()
    # Saved from the chat as "Apfel" without the article, under another Russian word.
    repo.list_for_user.return_value = [_card(7, "яблоко (фрукт)", "Apfel; Apfelbaum")]
    repo.set_details.return_value = True
    repo.insert_if_missing.return_value = True
    service = WordbankService(_goethe_sections(), repo, _settings("RU", "DE", native_lang="RU"))

    result = await service.add_topic_words(user_id=1, topic_number=10001)

    assert result is not None
    assert (result.added, result.enriched, result.skipped) == (1, 1, 2)
    repo.list_for_user.assert_awaited_once_with(user_id=1, source_lang="RU", target_lang="DE")
    repo.set_details.assert_awaited_once_with(
        card_id=7,
        user_id=1,
        details={"article": "der", "grammar": "die Äpfel", "example": "Ein Apfel, bitte.", "level": "A1"},
        source_ref="goethe:Apfel",
    )
    # Only the new word is inserted, with its details; the schedule-related arguments are the defaults.
    (insert,) = repo.insert_if_missing.await_args_list
    assert insert.kwargs["target_text"] == "sich ärgern"
    assert insert.kwargs["details"] == {"grammar": "ärgert · ärgerte · hat geärgert", "level": "A2"}
    assert insert.kwargs["source_ref"] == "goethe:ärgern"


@pytest.mark.asyncio
async def test_add_topic_words_matches_reflexive_and_article_spellings() -> None:
    repo = AsyncMock()
    repo.list_for_user.return_value = [_card(3, "сердиться", "ärgern"), _card(4, "яблоко", "der Apfel")]
    repo.set_details.side_effect = [True, False]  # the second card already had details
    service = WordbankService(_goethe_sections(), repo, _settings("RU", "DE", native_lang="RU"))

    result = await service.add_topic_words(user_id=1, topic_number=10001)

    assert result is not None
    assert (result.added, result.enriched) == (0, 1)
    assert [call.kwargs["card_id"] for call in repo.set_details.await_args_list] == [4, 3]
    repo.insert_if_missing.assert_not_awaited()


@pytest.mark.asyncio
async def test_add_topic_words_adds_a_word_listed_twice_in_a_topic_once() -> None:
    repo = AsyncMock()
    repo.list_for_user.return_value = []
    repo.insert_if_missing.return_value = True
    service = WordbankService(_goethe_sections(), repo, _settings("RU", "DE", native_lang="RU"))

    result = await service.add_topic_words(user_id=1, topic_number=10001)

    assert result is not None
    assert result.added == 2
    assert [c.kwargs["target_text"] for c in repo.insert_if_missing.await_args_list] == ["der Apfel", "sich ärgern"]


@pytest.mark.asyncio
async def test_plain_wordbank_topics_skip_the_card_lookup() -> None:
    repo = AsyncMock()
    repo.insert_if_missing.return_value = True
    service = WordbankService(_sections(), repo, _settings())

    await service.add_topic_words(user_id=1, topic_number=1)

    repo.list_for_user.assert_not_awaited()
    repo.set_details.assert_not_awaited()
    assert repo.insert_if_missing.await_args_list[0].kwargs["details"] is None


@pytest.mark.asyncio
async def test_a_word_whose_russian_side_is_taken_is_added_to_that_card_as_another_answer() -> None:
    repo = AsyncMock()
    repo.list_for_user.return_value = []
    repo.insert_if_missing.side_effect = [False, True]  # "яблоко" is already the key of another card
    service = WordbankService(_goethe_sections(), repo, _settings("RU", "DE", native_lang="RU"))

    result = await service.add_topic_words(user_id=1, topic_number=10001)

    assert result is not None
    assert (result.added, result.folded, result.skipped) == (1, 1, 2)
    (upsert,) = repo.upsert.await_args_list
    assert (upsert.kwargs["source_text"], upsert.kwargs["target_text"]) == ("яблоко", "der Apfel")


@pytest.mark.asyncio
async def test_plain_wordbank_words_with_a_taken_russian_side_are_still_just_skipped() -> None:
    repo = AsyncMock()
    repo.insert_if_missing.return_value = False
    service = WordbankService(_sections(), repo, _settings())

    result = await service.add_topic_words(user_id=1, topic_number=1)

    assert result is not None
    assert (result.added, result.folded, result.skipped) == (0, 0, 2)
    repo.upsert.assert_not_awaited()


@pytest.mark.asyncio
async def test_topic_progress_counts_words_the_user_already_has() -> None:
    repo = AsyncMock()
    # One typed in the chat without the article, one unrelated card.
    repo.list_for_user.return_value = [_card(7, "яблоко", "Apfel"), _card(8, "дом", "das Haus")]
    service = WordbankService(_goethe_sections(), repo, _settings("RU", "DE", native_lang="RU"))

    # The fixture topic lists der Apfel twice; both entries count as had.
    assert await service.topic_progress(user_id=1) == {10001: 2}
    repo.list_for_user.assert_awaited_once_with(user_id=1, source_lang="RU", target_lang="DE")


@pytest.mark.asyncio
async def test_topic_progress_works_for_a_reversed_pair_and_leaves_out_empty_topics() -> None:
    repo = AsyncMock()
    repo.list_for_user.return_value = []
    service = WordbankService(_sections(), repo, _settings("PL", "RU"))

    assert await service.topic_progress(user_id=1) == {}

    repo.list_for_user.return_value = [
        replace(_card(1, "ja", "я"), source_lang="PL", target_lang="RU"),
        replace(_card(2, "ty", "ты"), source_lang="PL", target_lang="RU"),
    ]
    assert await service.topic_progress(user_id=1) == {1: 2}


@pytest.mark.asyncio
async def test_topic_progress_is_empty_for_a_pair_without_russian() -> None:
    repo = AsyncMock()
    service = WordbankService(_sections(), repo, _settings("EN", "PL"))

    assert await service.topic_progress(user_id=1) == {}
    repo.list_for_user.assert_not_awaited()
