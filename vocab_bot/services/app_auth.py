"""
Signing in to the installed app (the PWA opened outside Telegram).

Inside Telegram the Mini App proves who the user is with signed `initData`; an app on the home screen
has nothing like it. So the bot, which already knows the user, hands out a one-time code (/login), the
app trades it for a random bearer token, and the token identifies the user from then on. The account is
the same Telegram account: cards, settings and access control do not change.

Only SHA-256 hashes of codes and tokens are stored. Codes are six digits, live ten minutes and work
once; wrong guesses are capped for the whole process (one API process per deployment), which keeps
guessing a live code impractical. A session lasts 180 days from its last use.
"""

from __future__ import annotations

import hashlib
import secrets
from collections import deque
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from vocab_bot.repositories import AppAuthRepository

CODE_DIGITS = 6
LOGIN_CODE_TTL = timedelta(minutes=10)
SESSION_TTL = timedelta(days=180)
FAILURE_WINDOW = timedelta(minutes=1)
MAX_FAILURES_PER_WINDOW = 10


class TooManyLoginAttempts(Exception):  # noqa: N818 — reads better at the call site than ...Error
    """Too many wrong codes lately; the app should ask the user to wait a minute."""


@dataclass(frozen=True)
class LoginResult:
    token: str
    user_id: int


def _hash(secret: str) -> str:
    return hashlib.sha256(secret.encode()).hexdigest()


def normalize_code(raw: str) -> str | None:
    """'123 456' / '123-456' → '123456'; anything that is not six digits → None."""
    digits = "".join(ch for ch in raw if not ch.isspace() and ch != "-")
    return digits if len(digits) == CODE_DIGITS and digits.isascii() and digits.isdigit() else None


def _utc_now() -> datetime:
    return datetime.now(tz=UTC)


class AppAuthService:
    def __init__(self, repo: AppAuthRepository, *, clock: Callable[[], datetime] = _utc_now) -> None:
        self._repo = repo
        self._clock = clock
        self._failures: deque[datetime] = deque()

    async def issue_login_code(self, user_id: int) -> str:
        """A fresh code for the user, replacing any earlier one."""
        now = self._clock()
        for _ in range(10):
            code = f"{secrets.randbelow(10**CODE_DIGITS):0{CODE_DIGITS}d}"
            if await self._repo.replace_login_code(
                user_id=user_id, code_hash=_hash(code), now=now, expires_at=now + LOGIN_CODE_TTL
            ):
                return code
        msg = "could not draw an unused login code"
        raise RuntimeError(msg)

    async def redeem_login_code(self, raw_code: str) -> LoginResult | None:
        """A new session for the code's user, or None for a wrong or expired code."""
        now = self._clock()
        while self._failures and now - self._failures[0] > FAILURE_WINDOW:
            self._failures.popleft()
        if len(self._failures) >= MAX_FAILURES_PER_WINDOW:
            raise TooManyLoginAttempts
        code = normalize_code(raw_code)
        user_id = None if code is None else await self._repo.redeem_login_code(code_hash=_hash(code), now=now)
        if user_id is None:
            self._failures.append(now)
            return None
        token = secrets.token_urlsafe(32)
        await self._repo.create_session(token_hash=_hash(token), user_id=user_id, now=now, expires_at=now + SESSION_TTL)
        return LoginResult(token=token, user_id=user_id)

    async def user_for_token(self, token: str) -> int | None:
        """The signed-in user, extending the session; None when the token is unknown or expired."""
        if not token:
            return None
        now = self._clock()
        return await self._repo.touch_session(token_hash=_hash(token), now=now, expires_at=now + SESSION_TTL)

    async def sign_out(self, token: str) -> None:
        if token:
            await self._repo.delete_session(token_hash=_hash(token))
