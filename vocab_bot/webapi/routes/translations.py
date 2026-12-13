from __future__ import annotations

import logging
from datetime import UTC, datetime, timedelta
from typing import Annotated

from fastapi import APIRouter, Path, Request

from vocab_bot.lang_detect import resolve_direction
from vocab_bot.translate import TranslationError
from vocab_bot.webapi.deps import ApiError, CurrentUser, HttpClientDep, SettingsDep, TranslationServiceDep
from vocab_bot.webapi.schemas import (
    CsvImportResponse,
    SavedCardResponse,
    SaveTranslationRequest,
    TranslateRequest,
    TranslationResponse,
)
from vocab_bot.word_csv import MAX_FILE_BYTES, WordCsvError

logger = logging.getLogger(__name__)

router = APIRouter()

# The same flow as a chat message: translate into a pending translation, then save one of its options
# as a card (handlers/messages.py and the `save:` callback). A translation nobody saves just stays
# pending, exactly as an ignored chat reply does.


@router.post("/translations", response_model=TranslationResponse)
async def translate(
    body: TranslateRequest,
    user: CurrentUser,
    settings: SettingsDep,
    translation_service: TranslationServiceDep,
    client: HttpClientDep,
) -> TranslationResponse:
    text = body.text.strip()
    if not text:
        raise ApiError(422, "empty_text", "nothing to translate")
    source_lang, target_lang = resolve_direction(text, settings.source_lang, settings.target_lang)
    try:
        pending = await translation_service.translate_and_store_pending(
            user_id=user.telegram_id, text=text, source_lang=source_lang, target_lang=target_lang, client=client
        )
    except TranslationError as error:
        raise ApiError(502, "translation_failed", str(error)) from error
    except Exception as error:
        logger.exception("translate failed")
        raise ApiError(502, "translation_failed", "the translator is unavailable right now") from error
    return TranslationResponse(
        id=pending.id,
        source_text=pending.source_text,
        source_lang=pending.source_lang,
        target_lang=pending.target_lang,
        options=list(pending.target_options),
    )


@router.post("/translations/{translation_id}/save", response_model=SavedCardResponse)
async def save_translation(
    translation_id: Annotated[str, Path(min_length=1, max_length=64)],
    body: SaveTranslationRequest,
    user: CurrentUser,
    settings: SettingsDep,
    translation_service: TranslationServiceDep,
) -> SavedCardResponse:
    saved = await translation_service.save_pending_as_card(
        pending_id=translation_id, user_id=user.telegram_id, option_index=body.option_index
    )
    if saved is None:
        raise ApiError(404, "translation_not_found", "the translation was already saved or has expired")
    return SavedCardResponse(
        source_text=saved.source_text,
        target_text=saved.target_text,
        source_lang=saved.source_lang,
        target_lang=saved.target_lang,
        first_review_at=datetime.now(tz=UTC) + timedelta(minutes=settings.short_review_interval_minutes),
    )


@router.post("/cards/import", response_model=CsvImportResponse)
async def import_csv(
    request: Request,
    user: CurrentUser,
    settings: SettingsDep,
    translation_service: TranslationServiceDep,
) -> CsvImportResponse:
    """A word list file as the raw request body (the app sends the picked file as is): every row a card."""
    declared = request.headers.get("content-length")
    if declared is not None and declared.isdigit() and int(declared) > MAX_FILE_BYTES:
        raise ApiError(413, "csv_too_large", f"the file is larger than {MAX_FILE_BYTES // 1024} KB")
    data = await request.body()
    try:
        result = await translation_service.import_csv(user_id=user.telegram_id, data=data)
    except WordCsvError as error:
        status = 413 if error.code in ("csv_too_large", "csv_too_many") else 422
        raise ApiError(status, error.code, str(error)) from error
    return CsvImportResponse(
        added=result.added,
        existing=result.existing,
        skipped=result.skipped,
        first_review_at=datetime.now(tz=UTC) + timedelta(minutes=settings.short_review_interval_minutes),
    )
