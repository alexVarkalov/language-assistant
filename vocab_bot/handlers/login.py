from __future__ import annotations

import html

from telegram import Update
from telegram.ext import ContextTypes

from vocab_bot.config import Settings
from vocab_bot.handlers.common import record_user_seen, user_has_access, user_locale
from vocab_bot.i18n import t
from vocab_bot.services import AppAuthService


async def cmd_login(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """/login: a one-time code for signing in to the app installed on a phone's home screen."""
    if update.effective_message is None:
        return
    settings: Settings = context.application.bot_data["settings"]
    user = await record_user_seen(update, context)
    if user is None:
        return
    locale = user_locale(user)
    if not user_has_access(user, settings):
        await update.effective_message.reply_text(t(locale, "access_disabled"))
        return

    auth_service: AppAuthService = context.application.bot_data["app_auth_service"]
    code = await auth_service.issue_login_code(user.telegram_id)
    await update.effective_message.reply_html(
        t(locale, "login_code", code=code, url=html.escape(settings.webapp_url or ""))
    )
