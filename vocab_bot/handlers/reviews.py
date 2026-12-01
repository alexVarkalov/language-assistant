from __future__ import annotations

import logging

from telegram import InlineKeyboardButton, InlineKeyboardMarkup, WebAppInfo
from telegram.error import BadRequest, Forbidden
from telegram.ext import ContextTypes

from vocab_bot.config import Settings
from vocab_bot.i18n import resolve_user_locale, t, t_count
from vocab_bot.services import DueNotificationService, DueSummary, PushService

logger = logging.getLogger(__name__)


def due_summary_keyboard(locale: str, settings: Settings) -> InlineKeyboardMarkup | None:
    if settings.webapp_url is None:
        return None
    return InlineKeyboardMarkup(
        [[InlineKeyboardButton(t(locale, "due_open_app"), web_app=WebAppInfo(url=settings.webapp_url))]]
    )


async def due_poll(context: ContextTypes.DEFAULT_TYPE) -> None:
    """Send one consolidated "N cards due" reminder per user, at the reminder slots the service picks."""
    settings: Settings = context.application.bot_data["settings"]
    notifier: DueNotificationService = context.application.bot_data["due_notification_service"]
    try:
        summaries = await notifier.collect()
    except Exception:
        logger.exception("due poll: failed to collect due summaries")
        return

    # Set when the deployment has VAPID_PRIVATE_KEY: users with the installed app's notifications on
    # get the reminder there, and Telegram only when no device took it.
    push_service: PushService | None = context.application.bot_data.get("push_service")

    for summary in summaries:
        user_id = summary.user.telegram_id
        locale = resolve_user_locale(summary.user)
        if push_service is not None and await _pushed(push_service, summary):
            await _mark_notified(notifier, user_id)
            continue
        try:
            await context.bot.send_message(
                chat_id=user_id,
                text=t_count(locale, "due_summary", summary.due_count),
                parse_mode="HTML",
                reply_markup=due_summary_keyboard(locale, settings),
            )
        except (Forbidden, BadRequest) as exc:
            # Blocked bot / deleted chat / unknown chat: retrying every poll only floods the log, so treat
            # it as delivered and try again at the user's next reminder slot.
            logger.warning("due poll: cannot reach user_id=%s (%s); retrying at the next slot", user_id, exc)
        except Exception:
            logger.exception("due poll: failed to notify user_id=%s", user_id)
            continue
        await _mark_notified(notifier, user_id)


async def _pushed(push_service: PushService, summary: DueSummary) -> bool:
    try:
        return await push_service.notify_due(summary.user, summary.due_count) > 0
    except Exception:
        logger.exception("due poll: push failed for user_id=%s; falling back to Telegram", summary.user.telegram_id)
        return False


async def _mark_notified(notifier: DueNotificationService, user_id: int) -> None:
    try:
        await notifier.mark_notified(user_id)
    except Exception:
        logger.exception("due poll: failed to record reminder for user_id=%s", user_id)
