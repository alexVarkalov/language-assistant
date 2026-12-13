from __future__ import annotations

from fastapi import APIRouter

from vocab_bot.i18n import resolve_user_locale
from vocab_bot.webapi.deps import (
    CurrentUser,
    ExerciseServiceDep,
    PushServiceDep,
    ReviewServiceDep,
    SettingsDep,
    WordbankServiceDep,
)
from vocab_bot.webapi.schemas import LangPair, MeResponse

router = APIRouter()


@router.get("/me", response_model=MeResponse)
async def get_me(
    user: CurrentUser,
    settings: SettingsDep,
    review_service: ReviewServiceDep,
    wordbank_service: WordbankServiceDep,
    push_service: PushServiceDep,
    exercise_service: ExerciseServiceDep,
) -> MeResponse:
    due_count = await review_service.count_due_for_user(user_id=user.telegram_id)
    return MeResponse(
        telegram_id=user.telegram_id,
        locale=resolve_user_locale(user),
        timezone=user.timezone or "UTC",
        lang_pair=LangPair(source=settings.source_lang, target=settings.target_lang),
        due_count=due_count,
        short_review_interval_minutes=settings.short_review_interval_minutes,
        has_wordbank=wordbank_service is not None,
        has_exercises=exercise_service is not None,
        push_key=push_service.public_key if push_service is not None else None,
    )
