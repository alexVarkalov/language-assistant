from __future__ import annotations

import logging
from datetime import UTC, datetime
from typing import Annotated

import httpx
from fastapi import Depends, Request

from vocab_bot.config import Settings
from vocab_bot.persistence import BotUser
from vocab_bot.services import (
    AppAuthService,
    PushService,
    ReviewService,
    TranslationService,
    UserService,
    user_has_access,
)
from vocab_bot.services.exercises import ExerciseService
from vocab_bot.services.speech import SpeechService
from vocab_bot.services.wordbank import WordbankService
from vocab_bot.webapi.auth import InitDataError, parse_and_validate_init_data

logger = logging.getLogger(__name__)

# Inside Telegram the app sends the signed initData; installed on a home screen it sends the bearer token
# it got for a /login code (services/app_auth.py).
AUTH_SCHEME = "tma"
BEARER_SCHEME = "bearer"


class ApiError(Exception):
    def __init__(self, status_code: int, error: str, message: str) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.error = error
        self.message = message


def get_settings(request: Request) -> Settings:
    return request.app.state.settings


def get_user_service(request: Request) -> UserService:
    return request.app.state.user_service


def get_app_auth_service(request: Request) -> AppAuthService:
    return request.app.state.app_auth_service


def get_review_service(request: Request) -> ReviewService:
    return request.app.state.review_service


def get_translation_service(request: Request) -> TranslationService:
    return request.app.state.translation_service


def get_http_client(request: Request) -> httpx.AsyncClient:
    return request.app.state.http_client


def get_wordbank_service(request: Request) -> WordbankService | None:
    """None when the deployment has no WORDBANK_PATH."""
    return getattr(request.app.state, "wordbank_service", None)


def get_exercise_service(request: Request) -> ExerciseService | None:
    """None when the deployment has no EXERCISES_PATH (no grammar tests)."""
    return getattr(request.app.state, "exercise_service", None)


def get_push_service(request: Request) -> PushService | None:
    """None when the deployment has no VAPID_PRIVATE_KEY (no notifications to the installed app)."""
    return getattr(request.app.state, "push_service", None)


def get_speech_service(request: Request) -> SpeechService | None:
    """None when the deployment has pronunciation switched off (TTS_PROVIDER=none)."""
    return getattr(request.app.state, "speech_service", None)


async def get_current_user(
    request: Request,
    settings: Annotated[Settings, Depends(get_settings)],
    user_service: Annotated[UserService, Depends(get_user_service)],
) -> BotUser:
    scheme, _, raw = request.headers.get("authorization", "").partition(" ")
    raw = raw.strip()
    if scheme.lower() == BEARER_SCHEME and raw:
        return await _user_for_token(raw, request, settings, user_service)
    if scheme.lower() != AUTH_SCHEME or not raw:
        raise ApiError(401, "missing_auth", "expected 'Authorization: tma <initData>' or 'Bearer <token>'")

    try:
        init_data = parse_and_validate_init_data(
            raw,
            settings.bot_token,
            now=datetime.now(tz=UTC),
            max_age_seconds=settings.webapp_initdata_max_age,
        )
    except InitDataError as exc:
        logger.warning("rejected initData: %s", exc)
        raise ApiError(401, "invalid_init_data", str(exc)) from exc

    user = await user_service.record_seen(
        telegram_id=init_data.telegram_id,
        username=init_data.username,
        first_name=init_data.first_name,
        last_name=init_data.last_name,
        language_code=init_data.language_code,
    )
    if not user_has_access(user, settings.admin_user_ids):
        raise ApiError(403, "access_disabled", "access to this bot is disabled for this user")
    return user


async def _user_for_token(token: str, request: Request, settings: Settings, user_service: UserService) -> BotUser:
    user_id = await get_app_auth_service(request).user_for_token(token)
    user = None if user_id is None else await user_service.get_user(user_id)
    if user is None:
        raise ApiError(401, "invalid_session", "the session is unknown or expired; sign in again")
    if not user_has_access(user, settings.admin_user_ids):
        raise ApiError(403, "access_disabled", "access to this bot is disabled for this user")
    return user


def bearer_token(request: Request) -> str | None:
    """The token of an `Authorization: Bearer <token>` header, else None."""
    scheme, _, raw = request.headers.get("authorization", "").partition(" ")
    if scheme.lower() != BEARER_SCHEME:
        return None
    return raw.strip() or None


CurrentUser = Annotated[BotUser, Depends(get_current_user)]
SettingsDep = Annotated[Settings, Depends(get_settings)]
ReviewServiceDep = Annotated[ReviewService, Depends(get_review_service)]
AppAuthServiceDep = Annotated[AppAuthService, Depends(get_app_auth_service)]
ExerciseServiceDep = Annotated[ExerciseService | None, Depends(get_exercise_service)]
PushServiceDep = Annotated[PushService | None, Depends(get_push_service)]
SpeechServiceDep = Annotated[SpeechService | None, Depends(get_speech_service)]
TranslationServiceDep = Annotated[TranslationService, Depends(get_translation_service)]
HttpClientDep = Annotated[httpx.AsyncClient, Depends(get_http_client)]
UserServiceDep = Annotated[UserService, Depends(get_user_service)]
WordbankServiceDep = Annotated[WordbankService | None, Depends(get_wordbank_service)]
