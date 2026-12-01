from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Annotated

from fastapi import APIRouter, Path

from vocab_bot.services.wordbank import WordbankService
from vocab_bot.webapi.deps import ApiError, CurrentUser, SettingsDep, WordbankServiceDep
from vocab_bot.webapi.schemas import (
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

# The bot's /wordbank in the app: browse books → sections → topics, preview a topic, add all its words
# (WordbankService.add_topic_words, the same call as the chat's "Add all" button).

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
    progress = await service.topic_progress(user_id=user.telegram_id)
    return WordbankTopicResponse(
        number=topic.number,
        title=topic.title,
        book=section.book,
        section=section.title,
        words=[WordbankWord(ru=word.ru, foreign=word.foreign) for word in topic.words],
        added_count=progress.get(topic.number, 0),
    )


@router.post("/wordbank/topics/{number}", response_model=WordbankAddResponse)
async def add_topic(
    number: TopicNumber, user: CurrentUser, settings: SettingsDep, wordbank_service: WordbankServiceDep
) -> WordbankAddResponse:
    service = _require(wordbank_service)
    result = await service.add_topic_words(user_id=user.telegram_id, topic_number=number)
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
