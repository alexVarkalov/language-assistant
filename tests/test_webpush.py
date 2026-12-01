from __future__ import annotations

import base64
import json

import http_ece
import httpx
import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec
from py_vapid import Vapid02

from vocab_bot.webpush import PushError, SubscriptionGone, WebPushSender, generate_private_key, is_push_endpoint

FCM = "https://fcm.googleapis.com/fcm/send/abc:def"


def _b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def _browser_keys() -> tuple[ec.EllipticCurvePrivateKey, str, bytes, str]:
    """What a browser holds for a subscription: its ECDH key pair and the auth secret."""
    key = ec.generate_private_key(ec.SECP256R1())
    point = key.public_key().public_bytes(serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint)
    auth = b"0123456789abcdef"
    return key, _b64(point), auth, _b64(auth)


@pytest.mark.parametrize(
    "endpoint",
    [
        FCM,
        "https://updates.push.services.mozilla.com/wpush/v2/gAAA",
        "https://web.push.apple.com/QGuQyavXut",
        "https://wns2-par02p.notify.windows.com/w/?token=x",
    ],
)
def test_accepts_browser_push_services(endpoint: str) -> None:
    assert is_push_endpoint(endpoint)


@pytest.mark.parametrize(
    "endpoint",
    [
        "http://fcm.googleapis.com/fcm/send/x",
        "https://evil.example.com/fcm.googleapis.com",
        "https://fcm.googleapis.com.evil.example.com/x",
        "https://notfcm.googleapis.com/x",
        "https://fcm.googleapis.com:8443/x",
        "https://user@fcm.googleapis.com/x",
        "https://127.0.0.1/x",
        "not a url",
    ],
)
def test_rejects_other_hosts(endpoint: str) -> None:
    assert not is_push_endpoint(endpoint)


def test_public_key_is_derived_from_the_private_key() -> None:
    private = generate_private_key()
    sender = WebPushSender(private, subject="https://vocab.example.com", client=httpx.AsyncClient())

    raw = base64.urlsafe_b64decode(sender.public_key + "==")
    assert len(raw) == 65 and raw[0] == 4  # uncompressed P-256 point, as pushManager.subscribe() expects
    assert WebPushSender(private, subject="x", client=httpx.AsyncClient()).public_key == sender.public_key


@pytest.mark.asyncio
async def test_send_posts_an_encrypted_signed_message_the_browser_can_read() -> None:
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(201)

    browser_key, p256dh, auth_secret, auth = _browser_keys()
    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        sender = WebPushSender(generate_private_key(), subject="https://vocab.example.com", client=client)
        await sender.send(endpoint=FCM, p256dh=p256dh, auth=auth, payload=b'{"title":"hi"}', ttl=60, topic="due")

    (request,) = seen
    assert str(request.url) == FCM
    assert request.headers["TTL"] == "60"
    assert request.headers["Topic"] == "due"
    assert request.headers["Content-Encoding"] == "aes128gcm"
    scheme, _, params = request.headers["Authorization"].partition(" ")
    assert scheme == "vapid"
    assert dict(p.split("=", 1) for p in params.split(","))["k"] == sender.public_key
    assert Vapid02.verify(request.headers["Authorization"])
    token = dict(p.split("=", 1) for p in params.split(","))["t"]
    claims = json.loads(base64.urlsafe_b64decode(token.split(".")[1] + "=="))
    assert claims["aud"] == "https://fcm.googleapis.com"
    assert claims["sub"] == "https://vocab.example.com"
    plain = http_ece.decrypt(request.content, private_key=browser_key, auth_secret=auth_secret, version="aes128gcm")
    assert plain == b'{"title":"hi"}'


@pytest.mark.asyncio
@pytest.mark.parametrize(("status", "error"), [(404, SubscriptionGone), (410, SubscriptionGone), (500, PushError)])
async def test_send_reports_refusals(status: int, error: type[Exception]) -> None:
    _key, p256dh, _secret, auth = _browser_keys()
    transport = httpx.MockTransport(lambda _request: httpx.Response(status))
    async with httpx.AsyncClient(transport=transport) as client:
        sender = WebPushSender(generate_private_key(), subject="https://x.example", client=client)
        with pytest.raises(error):
            await sender.send(endpoint=FCM, p256dh=p256dh, auth=auth, payload=b"x")


@pytest.mark.asyncio
async def test_send_never_posts_to_an_unknown_host() -> None:
    def handler(_request: httpx.Request) -> httpx.Response:
        raise AssertionError("must not be called")

    _key, p256dh, _secret, auth = _browser_keys()
    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        sender = WebPushSender(generate_private_key(), subject="https://x.example", client=client)
        with pytest.raises(SubscriptionGone):
            await sender.send(endpoint="https://evil.example.com/x", p256dh=p256dh, auth=auth, payload=b"x")


@pytest.mark.asyncio
async def test_send_treats_unusable_keys_as_a_dead_subscription() -> None:
    async with httpx.AsyncClient() as client:
        sender = WebPushSender(generate_private_key(), subject="https://x.example", client=client)
        with pytest.raises(SubscriptionGone):
            await sender.send(endpoint=FCM, p256dh="bad", auth="bad", payload=b"x")


@pytest.mark.asyncio
async def test_send_wraps_network_errors() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("down", request=request)

    _key, p256dh, _secret, auth = _browser_keys()
    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        sender = WebPushSender(generate_private_key(), subject="https://x.example", client=client)
        with pytest.raises(PushError):
            await sender.send(endpoint=FCM, p256dh=p256dh, auth=auth, payload=b"x")
