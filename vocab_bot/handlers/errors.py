from __future__ import annotations

import logging

from telegram import Update
from telegram.error import NetworkError
from telegram.ext import ContextTypes

from vocab_bot.i18n import normalize_locale, t

logger = logging.getLogger(__name__)


async def on_error(update: object, context: ContextTypes.DEFAULT_TYPE) -> None:
    """
    The bot's only error handler: log the failure and tell the user, instead of leaving them without a reply.

    Without one, PTB logs "No error handlers are registered" and the user hears nothing — the first /login
    bug looked exactly like that. A network hiccup while polling Telegram (no update, PTB retries by itself)
    is logged as a warning so the deployment check and the daily monitor stop reporting it as a failure.
    """
    error = context.error
    if update is None and isinstance(error, NetworkError):
        logger.warning("network error talking to Telegram (retried automatically): %s", error)
        return

    logger.error("unhandled error while processing an update", exc_info=error)
    if not isinstance(update, Update) or update.effective_message is None:
        return
    # Not the stored locale: the database may be what failed. Telegram's language code is always at hand.
    language = update.effective_user.language_code if update.effective_user is not None else None
    locale = normalize_locale((language or "").split("-", maxsplit=1)[0])
    if update.callback_query is not None:
        try:
            await update.callback_query.answer()
        except Exception:  # noqa: BLE001 — may already be answered; the reply below matters more
            logger.debug("could not answer the callback query", exc_info=True)
    try:
        await update.effective_message.reply_text(t(locale, "error_generic"))
    except Exception:  # noqa: BLE001 — an error handler must never raise
        logger.warning("could not tell the user about the error", exc_info=True)
