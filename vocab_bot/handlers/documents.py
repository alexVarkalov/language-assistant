from __future__ import annotations

import logging

from telegram import Update
from telegram.ext import ContextTypes, filters

from vocab_bot.config import Settings
from vocab_bot.handlers.common import record_user_seen, user_has_access, user_locale
from vocab_bot.i18n import t
from vocab_bot.services import TranslationService
from vocab_bot.word_csv import MAX_FILE_BYTES, WordCsvError

logger = logging.getLogger(__name__)

# A .csv sent as a document; some clients send CSV as text/plain or octet-stream, so the extension wins.
CSV_DOCUMENT = filters.Document.FileExtension("csv") | filters.Document.MimeType("text/csv")

_ERROR_KEYS = {
    "csv_too_large": "csv_import_too_large",
    "csv_too_many": "csv_import_too_many",
    "csv_encoding": "csv_import_encoding",
    "csv_unreadable": "csv_import_unreadable",
    "csv_no_words": "csv_import_no_words",
}


async def on_csv_document(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """A word list as a CSV file: every row becomes a card (`TranslationService.import_csv`)."""
    message = update.effective_message
    if update.effective_user is None or message is None or message.document is None:
        return

    settings: Settings = context.application.bot_data["settings"]
    user = await record_user_seen(update, context)
    if user is None:
        return
    locale = user_locale(user)
    if not user_has_access(user, settings):
        await message.reply_text(t(locale, "access_disabled"))
        return

    document = message.document
    if document.file_size is not None and document.file_size > MAX_FILE_BYTES:
        await message.reply_text(t(locale, "csv_import_too_large"))
        return

    file = await document.get_file()
    data = bytes(await file.download_as_bytearray())
    translation_service: TranslationService = context.application.bot_data["translation_service"]
    try:
        result = await translation_service.import_csv(user_id=update.effective_user.id, data=data)
    except WordCsvError as error:
        await message.reply_text(t(locale, _ERROR_KEYS.get(error.code, "csv_import_unreadable")))
        return
    await message.reply_text(
        t(locale, "csv_import_done", added=result.added, existing=result.existing, skipped=result.skipped)
    )
