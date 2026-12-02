from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import UTC, datetime, time

from vocab_bot.persistence import DEFAULT_DAILY_REMINDER_TIME, DEFAULT_REMINDERS_PER_DAY, BotUser
from vocab_bot.repositories import CardRepository, UserRepository
from vocab_bot.services.users import parse_reminder_time, user_has_access, user_zone

# Local times (in the user's timezone) at which a reminder may go out, per reminders-per-day option. The
# once-a-day one can be moved by the user (`users.daily_reminder_time`); the others are fixed.
_REMINDER_TIMES: Mapping[int, tuple[str, ...]] = {
    1: (DEFAULT_DAILY_REMINDER_TIME,),
    2: ("09:00", "19:00"),
    3: ("09:00", "14:00", "19:00"),
}


def _now() -> datetime:
    return datetime.now(tz=UTC)


@dataclass(frozen=True)
class DueSummary:
    user: BotUser
    due_count: int


def reminder_times(reminders_per_day: int, daily_time: str | None = None) -> tuple[str, ...]:
    """The daily reminder slots ("HH:MM", local) for an option; unknown values use the default option.

    `daily_time` is the user's own time for the once-a-day reminder; the other options ignore it.
    """
    if reminders_per_day not in _REMINDER_TIMES:
        reminders_per_day = DEFAULT_REMINDERS_PER_DAY
    if reminders_per_day == 1 and (custom := parse_reminder_time(daily_time)):
        return (custom,)
    return _REMINDER_TIMES[reminders_per_day]


def user_reminder_times(user: BotUser) -> tuple[str, ...]:
    return reminder_times(user.reminders_per_day, user.daily_reminder_time)


def latest_slot_passed(user: BotUser, *, now: datetime) -> datetime | None:
    """The most recent of today's reminder slots (user's local day) that is not in the future, if any."""
    local_now = now.astimezone(user_zone(user))
    slots = [
        local_now.replace(hour=slot.hour, minute=slot.minute, second=0, microsecond=0)
        for slot in map(time.fromisoformat, user_reminder_times(user))
    ]
    passed = [slot for slot in slots if slot <= local_now]
    return max(passed) if passed else None


def should_notify(user: BotUser, *, now: datetime) -> bool:
    """A user is reminded once per slot: when a slot has passed today and no reminder went out since it."""
    slot = latest_slot_passed(user, now=now)
    if slot is None:
        return False
    return user.due_notified_at is None or user.due_notified_at < slot


class DueNotificationService:
    """Decides who gets the consolidated "N cards due" reminder on each poll.

    Each user picks 1, 2 or 3 reminders a day; those map to local-time slots (see `_REMINDER_TIMES`; the
    once-a-day slot is the user's own time when they picked one).
    A reminder goes out at the first poll after a slot, only if the user has due cards and has not been
    reminded since that slot, so the queue filling up between slots waits for the next one.
    """

    def __init__(
        self,
        card_repo: CardRepository,
        user_repo: UserRepository,
        *,
        admin_user_ids: frozenset[int],
    ) -> None:
        self._card_repo = card_repo
        self._user_repo = user_repo
        self._admin_user_ids = admin_user_ids

    async def collect(self, *, now: datetime | None = None) -> list[DueSummary]:
        now = now or _now()
        counts = await self._card_repo.count_due_by_user()
        summaries: list[DueSummary] = []
        for user_id, due_count in counts.items():
            if due_count <= 0:
                continue
            user = await self._user_repo.get(user_id)
            if user is None or not user_has_access(user, self._admin_user_ids):
                continue
            if not should_notify(user, now=now):
                continue
            summaries.append(DueSummary(user=user, due_count=due_count))
        return summaries

    async def mark_notified(self, user_id: int, *, now: datetime | None = None) -> None:
        await self._user_repo.set_due_notified_at(user_id, now or _now())
