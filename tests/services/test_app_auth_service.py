from __future__ import annotations

import hashlib
from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock

import pytest

from vocab_bot.services.app_auth import (
    LOGIN_CODE_TTL,
    MAX_FAILURES_PER_WINDOW,
    SESSION_TTL,
    AppAuthService,
    TooManyLoginAttempts,
    normalize_code,
)

NOW = datetime(2026, 12, 1, 12, 0, tzinfo=UTC)


class Clock:
    def __init__(self) -> None:
        self.now = NOW

    def __call__(self) -> datetime:
        return self.now


def _sha(value: str) -> str:
    return hashlib.sha256(value.encode()).hexdigest()


def _service(repo: AsyncMock | None = None) -> tuple[AppAuthService, AsyncMock, Clock]:
    repo = repo or AsyncMock()
    clock = Clock()
    return AppAuthService(repo, clock=clock), repo, clock


@pytest.mark.parametrize(
    ("raw", "expected"),
    [("123456", "123456"), (" 123 456 ", "123456"), ("123-456", "123456"), ("12345", None), ("abcdef", None)],
)
def test_normalize_code(raw: str, expected: str | None) -> None:
    assert normalize_code(raw) == expected


def test_normalize_code_rejects_non_ascii_digits() -> None:
    assert normalize_code("١٢٣٤٥٦") is None


@pytest.mark.asyncio
async def test_issue_login_code_stores_only_the_hash() -> None:
    service, repo, _ = _service()
    repo.replace_login_code.return_value = True

    code = await service.issue_login_code(42)

    assert len(code) == 6 and code.isdigit()
    kwargs = repo.replace_login_code.await_args.kwargs
    assert kwargs == {"user_id": 42, "code_hash": _sha(code), "now": NOW, "expires_at": NOW + LOGIN_CODE_TTL}


@pytest.mark.asyncio
async def test_issue_login_code_draws_again_when_the_code_is_taken() -> None:
    service, repo, _ = _service()
    repo.replace_login_code.side_effect = [False, True]

    await service.issue_login_code(42)

    assert repo.replace_login_code.await_count == 2


@pytest.mark.asyncio
async def test_redeem_creates_a_session_for_the_codes_user() -> None:
    service, repo, _ = _service()
    repo.redeem_login_code.return_value = 42

    result = await service.redeem_login_code("123 456")

    assert result is not None and result.user_id == 42
    repo.redeem_login_code.assert_awaited_once_with(code_hash=_sha("123456"), now=NOW)
    repo.create_session.assert_awaited_once_with(
        token_hash=_sha(result.token), user_id=42, now=NOW, expires_at=NOW + SESSION_TTL
    )
    assert len(result.token) >= 40


@pytest.mark.asyncio
async def test_redeem_wrong_code_returns_none_without_a_session() -> None:
    service, repo, _ = _service()
    repo.redeem_login_code.return_value = None

    assert await service.redeem_login_code("000000") is None
    repo.create_session.assert_not_awaited()


@pytest.mark.asyncio
async def test_malformed_code_never_reaches_the_database_but_counts_as_a_failure() -> None:
    service, repo, _ = _service()

    for _ in range(MAX_FAILURES_PER_WINDOW):
        assert await service.redeem_login_code("nope") is None

    repo.redeem_login_code.assert_not_awaited()
    with pytest.raises(TooManyLoginAttempts):
        await service.redeem_login_code("123456")


@pytest.mark.asyncio
async def test_wrong_guesses_are_capped_then_allowed_again_after_the_window() -> None:
    service, repo, clock = _service()
    repo.redeem_login_code.return_value = None
    for _ in range(MAX_FAILURES_PER_WINDOW):
        await service.redeem_login_code("000000")

    with pytest.raises(TooManyLoginAttempts):
        await service.redeem_login_code("111111")
    assert repo.redeem_login_code.await_count == MAX_FAILURES_PER_WINDOW

    clock.now = NOW + timedelta(minutes=1, seconds=1)
    repo.redeem_login_code.return_value = 7
    result = await service.redeem_login_code("111111")
    assert result is not None and result.user_id == 7


@pytest.mark.asyncio
async def test_user_for_token_extends_the_session() -> None:
    service, repo, _ = _service()
    repo.touch_session.return_value = 42

    assert await service.user_for_token("tok") == 42
    repo.touch_session.assert_awaited_once_with(token_hash=_sha("tok"), now=NOW, expires_at=NOW + SESSION_TTL)


@pytest.mark.asyncio
async def test_empty_token_is_nobody() -> None:
    service, repo, _ = _service()

    assert await service.user_for_token("") is None
    repo.touch_session.assert_not_awaited()


@pytest.mark.asyncio
async def test_sign_out_deletes_the_session_by_hash() -> None:
    service, repo, _ = _service()

    await service.sign_out("tok")

    repo.delete_session.assert_awaited_once_with(token_hash=_sha("tok"))
