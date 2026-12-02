from __future__ import annotations

import dataclasses
import json
from unittest.mock import AsyncMock

import httpx
import pytest

from tests.helpers import make_user
from tests.webapi.conftest import make_settings
from vocab_bot.persistence import PushSubscription
from vocab_bot.services import InvalidSubscription, PushService, build_push_service
from vocab_bot.webpush import PushError, SubscriptionGone, generate_private_key

FCM = "https://fcm.googleapis.com/fcm/send/one"
APPLE = "https://web.push.apple.com/two"


def _service(subscriptions: list[PushSubscription] | None = None) -> tuple[PushService, AsyncMock, AsyncMock]:
    repo = AsyncMock()
    repo.list_for_user.return_value = subscriptions or []
    sender = AsyncMock()
    sender.public_key = "BKey"
    return PushService(repo, sender), repo, sender


@pytest.mark.asyncio
async def test_subscribe_saves_a_browser_subscription() -> None:
    service, repo, _ = _service()

    await service.subscribe(user_id=7, endpoint=FCM, p256dh="p", auth="a")

    repo.save.assert_awaited_once()
    assert repo.save.await_args.kwargs | {"now": None} == {
        "user_id": 7,
        "endpoint": FCM,
        "p256dh": "p",
        "auth": "a",
        "now": None,
    }


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("endpoint", "p256dh", "auth"),
    [
        ("https://evil.example.com/push", "p", "a"),
        (FCM + "x" * 2100, "p", "a"),
        (FCM, "", "a"),
        (FCM, "p", "a" * 300),
    ],
)
async def test_subscribe_refuses_what_it_would_not_post_to(endpoint: str, p256dh: str, auth: str) -> None:
    service, repo, _ = _service()

    with pytest.raises(InvalidSubscription):
        await service.subscribe(user_id=7, endpoint=endpoint, p256dh=p256dh, auth=auth)
    repo.save.assert_not_awaited()


@pytest.mark.asyncio
async def test_unsubscribe_only_touches_the_users_own_row() -> None:
    service, repo, _ = _service()

    await service.unsubscribe(user_id=7, endpoint=FCM)

    repo.delete.assert_awaited_once_with(endpoint=FCM, user_id=7)


@pytest.mark.asyncio
async def test_notify_due_sends_a_localized_reminder_to_every_device() -> None:
    subs = [PushSubscription(FCM, "p1", "a1"), PushSubscription(APPLE, "p2", "a2")]
    service, _, sender = _service(subs)

    delivered = await service.notify_due(make_user(telegram_id=7, preferred_locale="ru"), 5)

    assert delivered == 2
    assert [c.kwargs["endpoint"] for c in sender.send.await_args_list] == [FCM, APPLE]
    call = sender.send.await_args_list[0].kwargs
    assert (call["p256dh"], call["auth"], call["topic"]) == ("p1", "a1", "due")
    assert json.loads(call["payload"]) == {
        "title": "Пора повторять",
        "body": "У вас 5 карточек к повторению.",
        "tag": "due",
        "url": "/",
        "badge": 5,
    }


@pytest.mark.asyncio
async def test_each_language_pair_tags_its_reminder_so_one_app_shows_them_side_by_side() -> None:
    repo = AsyncMock()
    repo.list_for_user.return_value = [PushSubscription(FCM, "p", "a")]
    sender = AsyncMock()
    service = PushService(repo, sender, pair="RU-DE", label="DE")

    await service.notify_due(make_user(telegram_id=7, preferred_locale="ru"), 2)

    payload = json.loads(sender.send.await_args.kwargs["payload"])
    assert (payload["title"], payload["tag"]) == ("Пора повторять · DE", "due-RU-DE")


@pytest.mark.asyncio
async def test_a_dead_subscription_is_forgotten_and_a_failing_one_kept() -> None:
    subs = [PushSubscription(FCM, "p1", "a1"), PushSubscription(APPLE, "p2", "a2")]
    service, repo, sender = _service(subs)
    sender.send.side_effect = [SubscriptionGone("410"), PushError("500")]

    delivered = await service.notify_due(make_user(telegram_id=7), 1)

    assert delivered == 0  # the caller falls back to Telegram
    repo.delete.assert_awaited_once_with(endpoint=FCM)


@pytest.mark.asyncio
async def test_nothing_is_delivered_without_subscriptions() -> None:
    service, _, sender = _service([])

    assert await service.notify_due(make_user(telegram_id=7), 3) == 0
    sender.send.assert_not_awaited()


@pytest.mark.asyncio
async def test_send_test_says_notifications_work() -> None:
    service, _, sender = _service([PushSubscription(FCM, "p", "a")])

    assert await service.send_test(make_user(telegram_id=7, preferred_locale="en")) == 1
    payload = json.loads(sender.send.await_args.kwargs["payload"])
    assert payload["title"] == "Notifications work"
    assert sender.send.await_args.kwargs["topic"] is None


@pytest.mark.asyncio
async def test_build_push_service_needs_a_vapid_key() -> None:
    async with httpx.AsyncClient() as client:
        assert build_push_service(make_settings(), AsyncMock(), client) is None
        settings = dataclasses.replace(
            make_settings(), vapid_private_key=generate_private_key(), webapp_url="https://vocab.example.com"
        )
        service = build_push_service(settings, AsyncMock(), client)
        assert service is not None and service.public_key.startswith("B")
