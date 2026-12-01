"""
Web Push to browsers (RFC 8030 delivery, RFC 8291 payload encryption, RFC 8292 VAPID), for the installed
app's reminders. `pywebpush` encrypts and `py_vapid` signs; the request itself goes through the process's
shared httpx client, so nothing blocks the event loop.

Only endpoints of the known browser push services are accepted: the server POSTs to whatever URL a
subscription names, so an arbitrary one would let a signed-in user make it call any host.
"""

from __future__ import annotations

import base64
import time
from urllib.parse import urlsplit

import httpx
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec
from py_vapid import Vapid02
from pywebpush import WebPusher

# Chrome/Android (FCM), Firefox (Mozilla autopush), Edge (WNS), Safari and iOS home-screen apps (APNs).
PUSH_SERVICE_HOSTS = ("fcm.googleapis.com", "push.services.mozilla.com", "notify.windows.com", "push.apple.com")
# How long a push service may hold a message for an offline device; a reminder older than this is stale.
DEFAULT_TTL_SECONDS = 6 * 60 * 60
VAPID_TOKEN_LIFETIME_SECONDS = 12 * 60 * 60


class PushError(Exception):
    """The push service refused the message; it may work next time."""


class SubscriptionGone(PushError):
    """404/410: the browser dropped the subscription (unsubscribed, app removed); forget it."""


def is_push_endpoint(endpoint: str) -> bool:
    parts = urlsplit(endpoint)
    host = (parts.hostname or "").lower()
    if parts.scheme != "https" or parts.port not in (None, 443) or parts.username or parts.password:
        return False
    return any(host == allowed or host.endswith("." + allowed) for allowed in PUSH_SERVICE_HOSTS)


def _b64url(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def generate_private_key() -> str:
    """A new VAPID private key as VAPID_PRIVATE_KEY expects it: base64url of the raw 32-byte scalar."""
    key = ec.generate_private_key(ec.SECP256R1())
    return _b64url(key.private_numbers().private_value.to_bytes(32, "big"))


class WebPushSender:
    def __init__(self, private_key: str, *, subject: str, client: httpx.AsyncClient) -> None:
        """`subject` is the VAPID contact, a mailto: or https: URL (the app's own URL is enough)."""
        self._vapid = Vapid02.from_string(private_key)
        self._subject = subject
        self._client = client
        point = self._vapid.public_key.public_bytes(
            serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint
        )
        # What the browser's pushManager.subscribe() takes as applicationServerKey.
        self.public_key = _b64url(point)

    async def send(
        self,
        *,
        endpoint: str,
        p256dh: str,
        auth: str,
        payload: bytes,
        ttl: int = DEFAULT_TTL_SECONDS,
        topic: str | None = None,
    ) -> None:
        """Raises SubscriptionGone when the subscription is dead, PushError on any other refusal."""
        if not is_push_endpoint(endpoint):
            raise SubscriptionGone(f"not a known push service: {urlsplit(endpoint).hostname}")
        try:
            body = WebPusher({"endpoint": endpoint, "keys": {"p256dh": p256dh, "auth": auth}}).encode(
                payload, "aes128gcm"
            )["body"]
        except Exception as exc:  # malformed keys: the subscription can never work
            raise SubscriptionGone(f"cannot encrypt for this subscription: {exc}") from exc
        parts = urlsplit(endpoint)
        claims = {
            "aud": f"{parts.scheme}://{parts.netloc}",
            "exp": int(time.time()) + VAPID_TOKEN_LIFETIME_SECONDS,
            "sub": self._subject,
        }
        headers = {
            **self._vapid.sign(claims),
            "TTL": str(ttl),
            "Content-Encoding": "aes128gcm",
            "Content-Type": "application/octet-stream",
            "Urgency": "normal",
        }
        if topic:
            # A newer message with the same topic replaces one still waiting for the device.
            headers["Topic"] = topic
        try:
            response = await self._client.post(endpoint, content=body, headers=headers, timeout=15)
        except httpx.HTTPError as exc:
            raise PushError(f"push service unreachable: {exc!r}") from exc
        if response.status_code in (404, 410):
            raise SubscriptionGone(f"push service says {response.status_code}")
        if response.status_code >= 300:
            raise PushError(f"push service answered {response.status_code}: {response.text[:200]}")
