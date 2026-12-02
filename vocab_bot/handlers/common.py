from __future__ import annotations

from datetime import datetime
from zoneinfo import ZoneInfo

from telegram import Update
from telegram.ext import ContextTypes

from vocab_bot.config import Settings
from vocab_bot.i18n import DEFAULT_LOCALE, resolve_user_locale, t
from vocab_bot.persistence import REMINDER_OPTIONS, BotUser
from vocab_bot.services import UserService, reminder_times, user_zone
from vocab_bot.services import user_has_access as _user_has_access


def format_langs(source_lang: str, target_lang: str) -> str:
    return f"{source_lang}→{target_lang}"


def format_pair(lang_a: str, lang_b: str) -> str:
    return f"{lang_a}↔{lang_b}"


def user_timezone(user: BotUser) -> ZoneInfo:
    return user_zone(user)


def format_user_datetime(when: datetime, user: BotUser) -> str:
    timezone = user_timezone(user)
    return when.astimezone(timezone).strftime(f"%Y-%m-%d %H:%M {timezone.key}")


def format_user_timezone(user: BotUser) -> str:
    return user.timezone or "UTC"


def parse_reminders_option(raw: str | None) -> int | None:
    """Parse a user-typed reminders-per-day value; anything that is not one of the options yields None."""
    value = (raw or "").strip()
    if not value.isdigit():
        return None
    option = int(value)
    return option if option in REMINDER_OPTIONS else None


def format_reminder_times(reminders_per_day: int, daily_time: str | None = None) -> str:
    """Reminder slots as local wall-clock times, e.g. "09:00, 19:00" (`daily_time`: the user's own once-a-day time)."""
    return ", ".join(reminder_times(reminders_per_day, daily_time))


async def record_user_seen(update: Update, context: ContextTypes.DEFAULT_TYPE) -> BotUser | None:
    telegram_user = update.effective_user
    if telegram_user is None:
        return None

    user_service: UserService = context.application.bot_data["user_service"]
    return await user_service.record_seen(
        telegram_id=telegram_user.id,
        username=telegram_user.username,
        first_name=telegram_user.first_name,
        last_name=telegram_user.last_name,
        language_code=telegram_user.language_code,
    )


def user_has_access(user: BotUser, settings: Settings) -> bool:
    return _user_has_access(user, settings.admin_user_ids)


def user_locale(user: BotUser) -> str:
    return resolve_user_locale(user)


async def require_admin(update: Update, context: ContextTypes.DEFAULT_TYPE) -> bool:
    if update.effective_user is None or update.effective_message is None:
        return False

    user = await record_user_seen(update, context)
    settings: Settings = context.application.bot_data["settings"]
    if update.effective_user.id in settings.admin_user_ids:
        return True

    locale = resolve_user_locale(user) if user is not None else DEFAULT_LOCALE
    await update.effective_message.reply_text(t(locale, "admin_only"))
    return False


def parse_target_user_id(args: list[str] | tuple[str, ...] | None) -> int | None:
    if not args:
        return None
    try:
        return int(args[0])
    except ValueError:
        return None


def format_user_display(user: BotUser) -> str:
    if user.username:
        return f"@{user.username}"
    full_name = " ".join(part for part in (user.first_name, user.last_name) if part)
    return full_name or "no profile name"
