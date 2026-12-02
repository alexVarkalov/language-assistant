from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Annotated

from fastapi import APIRouter, Body, Path

from vocab_bot.services.wordbank import WordbankService
from vocab_bot.webapi.deps import ApiError, CurrentUser, SettingsDep, WordbankServiceDep
from vocab_bot.webapi.schemas import (
    WordbankAddRequest,
    WordbankAddResponse,
    WordbankBook,
    WordbankResponse,
    WordbankSection,
    WordbankTopicResponse,
    WordbankTopicSummary,
    WordbankWord,
)
from vocab_bot.wordbank import books

router = APIRouter()

# The bot's /wordbank in the app: browse books → sections → topics, preview a topic, add its words — all, or
# the ones the user ticked (WordbankService.add_topic_words, the same call as the chat's "Add all" button).

TopicNumber = Annotated[int, Path(ge=0)]


def _require(service: WordbankService | None) -> WordbankService:
    if service is None:
        raise ApiError(404, "wordbank_disabled", "this deployment has no wordbank")
    return service


@router.get("/wordbank", response_model=WordbankResponse)
async def get_wordbank(user: CurrentUser, wordbank_service: WordbankServiceDep) -> WordbankResponse:
    service = _require(wordbank_service)
    sections = service.list_sections()
    progress = await service.topic_progress(user_id=user.telegram_id)
    return WordbankResponse(
        books=[
            WordbankBook(
                title=book,
                sections=[
                    WordbankSection(
                        title=section.title,
                        topics=[
                            WordbankTopicSummary(
                                number=topic.number,
                                title=topic.title,
                                word_count=len(topic.words),
                                added_count=progress.get(topic.number, 0),
                            )
                            for topic in section.topics
                        ],
                    )
                    for section in sections
                    if section.book == book
                ],
            )
            for book in books(sections)
        ]
    )


@router.get("/wordbank/topics/{number}", response_model=WordbankTopicResponse)
async def get_topic(
    number: TopicNumber, user: CurrentUser, wordbank_service: WordbankServiceDep
) -> WordbankTopicResponse:
    service = _require(wordbank_service)
    found = service.get_topic(number)
    if found is None:
        raise ApiError(404, "topic_not_found", f"no topic {number}")
    section, topic = found
    in_cards = await service.words_in_cards(user_id=user.telegram_id, topic=topic)
    return WordbankTopicResponse(
        number=topic.number,
        title=topic.title,
        book=section.book,
        section=section.title,
        words=[
            WordbankWord(ru=word.ru, foreign=word.foreign, in_cards=have)
            for word, have in zip(topic.words, in_cards, strict=True)
        ],
        added_count=sum(in_cards),
    )


@router.post("/wordbank/topics/{number}", response_model=WordbankAddResponse)
async def add_topic(
    number: TopicNumber,
    user: CurrentUser,
    settings: SettingsDep,
    wordbank_service: WordbankServiceDep,
    body: Annotated[WordbankAddRequest | None, Body()] = None,
) -> WordbankAddResponse:
    service = _require(wordbank_service)
    found = service.get_topic(number)
    if found is None:
        raise ApiError(404, "topic_not_found", f"no topic {number}")
    words: set[str] | None = None
    if body is not None:
        words = set(body.words)
        unknown = words - {word.foreign for word in found[1].words}
        if unknown:
            raise ApiError(422, "unknown_words", f"{len(unknown)} of the words are not in topic {number}")
    result = await service.add_topic_words(user_id=user.telegram_id, topic_number=number, words=words)
    if result is None:
        raise ApiError(404, "topic_not_found", f"no topic {number}")
    return WordbankAddResponse(
        topic_title=result.topic_title,
        added=result.added,
        skipped=result.skipped,
        enriched=result.enriched,
        folded=result.folded,
        first_review_at=datetime.now(tz=UTC) + timedelta(minutes=settings.short_review_interval_minutes),
    )
