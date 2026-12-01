from __future__ import annotations

from fastapi import APIRouter

from vocab_bot.i18n import SUPPORTED_LOCALES, resolve_user_locale
from vocab_bot.persistence import REMINDER_OPTIONS, BotUser
from vocab_bot.services.notifications import reminder_hours
from vocab_bot.webapi.deps import ApiError, CurrentUser, UserServiceDep
from vocab_bot.webapi.schemas import ReminderOption, SettingsResponse, SettingsUpdate

router = APIRouter()

# The bot's /menu, /locale, /timezone and /reminders in the app. Same user row, so a change here is what
# the bot uses for its messages and reminders too.


def _settings_response(user: BotUser) -> SettingsResponse:
    return SettingsResponse(
        locale=resolve_user_locale(user),
        locales=list(SUPPORTED_LOCALES),
        timezone=user.timezone,
        reminders_per_day=user.reminders_per_day,
        reminder_options=[
            ReminderOption(value=option, times=[f"{hour:02d}:00" for hour in reminder_hours(option)])
            for option in REMINDER_OPTIONS
        ],
    )


@router.get("/settings", response_model=SettingsResponse)
async def get_settings(user: CurrentUser) -> SettingsResponse:
    return _settings_response(user)


@router.put("/settings", response_model=SettingsResponse)
async def update_settings(body: SettingsUpdate, user: CurrentUser, user_service: UserServiceDep) -> SettingsResponse:
    # Validate everything before changing anything, so a bad field leaves the others untouched.
    if body.locale is not None and body.locale not in SUPPORTED_LOCALES:
        raise ApiError(422, "invalid_locale", f"locale must be one of {', '.join(SUPPORTED_LOCALES)}")
    if body.reminders_per_day is not None and body.reminders_per_day not in REMINDER_OPTIONS:
        raise ApiError(422, "invalid_reminders", f"reminders_per_day must be one of {REMINDER_OPTIONS}")
    updated = user
    if body.timezone is not None:
        try:
            updated = await user_service.set_timezone(user.telegram_id, body.timezone)
        except ValueError as error:
            raise ApiError(422, "invalid_timezone", str(error)) from error
    if body.locale is not None:
        updated = await user_service.set_locale(user.telegram_id, body.locale)
    if body.reminders_per_day is not None:
        updated = await user_service.set_reminders_per_day(user.telegram_id, body.reminders_per_day)
    return _settings_response(updated)
