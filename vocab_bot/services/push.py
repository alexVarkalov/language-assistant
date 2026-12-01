from __future__ import annotations

import json
import logging
from datetime import UTC, datetime
from typing import Protocol

import httpx

from vocab_bot.config import Settings
from vocab_bot.i18n import resolve_user_locale, t, t_count
from vocab_bot.persistence import BotUser
from vocab_bot.repositories import PushRepository
from vocab_bot.webpush import PushError, SubscriptionGone, WebPushSender, is_push_endpoint

logger = logging.getLogger(__name__)

MAX_ENDPOINT_LENGTH = 2048
MAX_KEY_LENGTH = 256


class PushSender(Protocol):
    public_key: str

    async def send(
        self, *, endpoint: str, p256dh: str, auth: str, payload: bytes, ttl: int = ..., topic: str | None = None
    ) -> None: ...


class InvalidSubscription(ValueError):
    """The app sent a subscription this server will not post to."""


class PushService:
    """Notifications to the installed app (Web Push): who is subscribed and what they are sent.

    A user with at least one working subscription gets the due-cards reminder here instead of in
    Telegram (see `due_poll`); a subscription the push service calls dead is forgotten on the spot.
    """

    def __init__(self, repo: PushRepository, sender: PushSender) -> None:
        self._repo = repo
        self._sender = sender

    @property
    def public_key(self) -> str:
        return self._sender.public_key

    async def subscribe(self, *, user_id: int, endpoint: str, p256dh: str, auth: str) -> None:
        if len(endpoint) > MAX_ENDPOINT_LENGTH or not is_push_endpoint(endpoint):
            raise InvalidSubscription("the endpoint is not a known browser push service")
        if not (0 < len(p256dh) <= MAX_KEY_LENGTH and 0 < len(auth) <= MAX_KEY_LENGTH):
            raise InvalidSubscription("the subscription keys are missing or too long")
        await self._repo.save(user_id=user_id, endpoint=endpoint, p256dh=p256dh, auth=auth, now=datetime.now(tz=UTC))

    async def unsubscribe(self, *, user_id: int, endpoint: str) -> None:
        await self._repo.delete(endpoint=endpoint, user_id=user_id)

    async def notify_due(self, user: BotUser, due_count: int) -> int:
        """The "N cards to review" reminder; returns how many devices accepted it (0 = use Telegram)."""
        locale = resolve_user_locale(user)
        message = {
            "title": t(locale, "push_due_title"),
            "body": t_count(locale, "push_due_body", due_count),
            "tag": "due",
            "url": "/",
            "badge": due_count,
        }
        return await self._send(user.telegram_id, message, topic="due")

    async def send_test(self, user: BotUser) -> int:
        locale = resolve_user_locale(user)
        message = {
            "title": t(locale, "push_test_title"),
            "body": t(locale, "push_test_body"),
            "tag": "test",
            "url": "/",
        }
        return await self._send(user.telegram_id, message, topic=None)

    async def _send(self, user_id: int, message: dict[str, object], *, topic: str | None) -> int:
        payload = json.dumps(message, ensure_ascii=False).encode()
        delivered = 0
        for subscription in await self._repo.list_for_user(user_id):
            try:
                await self._sender.send(
                    endpoint=subscription.endpoint,
                    p256dh=subscription.p256dh,
                    auth=subscription.auth,
                    payload=payload,
                    topic=topic,
                )
            except SubscriptionGone as exc:
                logger.info("push: dropping a dead subscription of user_id=%s (%s)", user_id, exc)
                await self._repo.delete(endpoint=subscription.endpoint)
            except PushError as exc:
                logger.warning("push: delivery failed for user_id=%s: %s", user_id, exc)
            else:
                delivered += 1
        return delivered


def build_push_service(settings: Settings, repo: PushRepository, client: httpx.AsyncClient) -> PushService | None:
    """None without VAPID_PRIVATE_KEY. The bot (reminders) and the API (subscribe, test) build the same one."""
    if settings.vapid_private_key is None or settings.webapp_url is None:
        return None
    return PushService(repo, WebPushSender(settings.vapid_private_key, subject=settings.webapp_url, client=client))
