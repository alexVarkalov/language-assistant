from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Path, Query, Response

from vocab_bot.services.speech import SpeechUnavailableError
from vocab_bot.webapi.deps import ApiError, CurrentUser, ReviewServiceDep, SpeechServiceDep
from vocab_bot.webapi.schemas import GradeRequest, GradeResponse, KnownResponse, QueueCard, QueueResponse

router = APIRouter()


@router.get("/reviews/queue", response_model=QueueResponse)
async def get_queue(
    user: CurrentUser,
    review_service: ReviewServiceDep,
    speech_service: SpeechServiceDep,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    first: Annotated[int | None, Query(ge=1)] = None,
) -> QueueResponse:
    due = await review_service.list_due_cards_for_user(user_id=user.telegram_id, limit=limit, first_card_id=first)
    total_due = await review_service.count_due_for_user(user_id=user.telegram_id)
    cards = [
        QueueCard.from_due(item, speech_service.speak_face(item) if speech_service is not None else None)
        for item in due
    ]
    return QueueResponse(cards=cards, total_due=total_due)


@router.post("/reviews/{card_id}/grade", response_model=GradeResponse)
async def grade_card(
    card_id: Annotated[int, Path(ge=1)],
    body: GradeRequest,
    user: CurrentUser,
    review_service: ReviewServiceDep,
) -> GradeResponse:
    result = await review_service.apply_grade(card_id=card_id, user_id=user.telegram_id, quality=body.quality)
    if result is None:
        raise ApiError(404, "card_not_found", "card not found")
    return GradeResponse.from_result(card_id, result)


@router.post("/reviews/{card_id}/known", response_model=KnownResponse)
async def mark_card_known(
    card_id: Annotated[int, Path(ge=1)],
    user: CurrentUser,
    review_service: ReviewServiceDep,
) -> KnownResponse:
    if not await review_service.mark_known(card_id=card_id, user_id=user.telegram_id):
        raise ApiError(404, "card_not_found", "card not found")
    return KnownResponse(card_id=card_id, known=True)


@router.delete("/reviews/{card_id}/known", response_model=KnownResponse)
async def unmark_card_known(
    card_id: Annotated[int, Path(ge=1)],
    user: CurrentUser,
    review_service: ReviewServiceDep,
) -> KnownResponse:
    if not await review_service.unmark_known(card_id=card_id, user_id=user.telegram_id):
        raise ApiError(404, "card_not_found", "card not found")
    return KnownResponse(card_id=card_id, known=False)


# Clips never change for a given card text and voice; let the webview keep them for a week.
AUDIO_CACHE_CONTROL = "private, max-age=604800"


@router.get("/reviews/{card_id}/audio", response_class=Response)
async def card_audio(
    card_id: Annotated[int, Path(ge=1)],
    user: CurrentUser,
    speech_service: SpeechServiceDep,
) -> Response:
    if speech_service is None:
        raise ApiError(404, "speech_disabled", "pronunciation is switched off on this deployment")
    try:
        audio = await speech_service.audio_for_card(card_id=card_id, user_id=user.telegram_id)
    except SpeechUnavailableError as error:
        raise ApiError(503, "speech_unavailable", "the speech service is unavailable right now") from error
    if audio is None:
        raise ApiError(404, "card_not_found", "card not found or nothing to pronounce")
    return Response(content=audio.data, media_type=audio.media_type, headers={"Cache-Control": AUDIO_CACHE_CONTROL})
