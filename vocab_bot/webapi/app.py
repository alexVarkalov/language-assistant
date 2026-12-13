from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

import httpx
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from vocab_bot.config import Settings
from vocab_bot.db import Database
from vocab_bot.exercises import load_exercises
from vocab_bot.repositories import (
    AppAuthRepository,
    CardRepository,
    ExerciseRepository,
    PendingRepository,
    PushRepository,
    UserRepository,
)
from vocab_bot.services import (
    AppAuthService,
    ReviewService,
    TranslationService,
    UserService,
    build_push_service,
    scheduler_from_settings,
)
from vocab_bot.services.exercises import ExerciseService
from vocab_bot.services.speech import SpeechService
from vocab_bot.services.wordbank import WordbankService
from vocab_bot.speech import build_synthesizer
from vocab_bot.webapi.deps import ApiError
from vocab_bot.webapi.routes import (
    auth_router,
    exercises_router,
    manifest_router,
    me_router,
    push_router,
    reviews_router,
    settings_router,
    translations_router,
    wordbank_router,
)
from vocab_bot.wordbank import load_wordbank


def create_app(settings: Settings, *, db: Database | None = None) -> FastAPI:
    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        database = db if db is not None else Database(settings.database_url)
        await database.init()
        app.state.db = database
        app.state.user_service = UserService(UserRepository(database))
        app.state.app_auth_service = AppAuthService(AppAuthRepository(database))
        app.state.review_service = ReviewService(
            CardRepository(database),
            short_interval_minutes=settings.short_review_interval_minutes,
            native_lang=settings.native_lang,
            scheduler=scheduler_from_settings(settings),
        )
        synthesizer = build_synthesizer(settings)
        app.state.speech_service = (
            SpeechService(
                synthesizer,
                CardRepository(database),
                cache_dir=Path(settings.tts_cache_dir),
                native_lang=settings.native_lang,
            )
            if synthesizer is not None
            else None
        )
        app.state.translation_service = TranslationService(
            settings, PendingRepository(database), CardRepository(database)
        )
        # The same files the bot loads (WORDBANK_PATH); None hides the app's Words tab.
        app.state.wordbank_service = (
            WordbankService(load_wordbank(settings.wordbank_path), CardRepository(database), settings)
            if settings.wordbank_path is not None
            else None
        )
        # Grammar tests (EXERCISES_PATH, files only the API reads); None hides the app's Tests tab. A bad file
        # stops the start, so `scripts/exercises/validate.py` is run before deploying them.
        app.state.exercise_service = (
            ExerciseService(load_exercises(settings.exercises_path), ExerciseRepository(database))
            if settings.exercises_path is not None
            else None
        )
        app.state.http_client = httpx.AsyncClient()
        # Same VAPID key as the bot, which sends the reminders; None hides the app's notifications switch.
        app.state.push_service = build_push_service(settings, PushRepository(database), app.state.http_client)
        try:
            yield
        finally:
            await app.state.http_client.aclose()

    app = FastAPI(
        title="vocab_bot Mini App API",
        lifespan=lifespan,
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
    )
    app.state.settings = settings

    @app.exception_handler(ApiError)
    async def _api_error(_request: Request, exc: ApiError) -> JSONResponse:
        return JSONResponse(status_code=exc.status_code, content={"error": exc.error, "message": exc.message})

    @app.exception_handler(RequestValidationError)
    async def _validation_error(_request: Request, exc: RequestValidationError) -> JSONResponse:
        return JSONResponse(status_code=422, content={"error": "validation_error", "message": str(exc)})

    @app.exception_handler(StarletteHTTPException)
    async def _http_error(_request: Request, exc: StarletteHTTPException) -> JSONResponse:
        return JSONResponse(
            status_code=exc.status_code,
            content={"error": f"http_{exc.status_code}", "message": str(exc.detail)},
        )

    @app.get("/api/health")
    async def health() -> dict[str, str]:
        return {"status": "ok"}

    app.include_router(auth_router, prefix="/api")
    app.include_router(exercises_router, prefix="/api")
    app.include_router(manifest_router, prefix="/api")
    app.include_router(me_router, prefix="/api")
    app.include_router(push_router, prefix="/api")
    app.include_router(reviews_router, prefix="/api")
    app.include_router(translations_router, prefix="/api")
    app.include_router(settings_router, prefix="/api")
    app.include_router(wordbank_router, prefix="/api")
    return app
