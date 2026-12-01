"""Signing in from the installed app (outside Telegram): trade a /login code for a bearer token."""

from __future__ import annotations

from fastapi import APIRouter, Request, Response

from vocab_bot.services import TooManyLoginAttempts
from vocab_bot.webapi.deps import ApiError, AppAuthServiceDep, bearer_token
from vocab_bot.webapi.schemas import LoginRequest, LoginResponse

router = APIRouter()


@router.post("/auth/login", response_model=LoginResponse)
async def login(body: LoginRequest, auth_service: AppAuthServiceDep) -> LoginResponse:
    try:
        result = await auth_service.redeem_login_code(body.code)
    except TooManyLoginAttempts as exc:
        raise ApiError(429, "too_many_attempts", "too many wrong codes; try again in a minute") from exc
    if result is None:
        raise ApiError(401, "invalid_code", "the code is wrong or expired; send /login to the bot again")
    return LoginResponse(token=result.token)


@router.post("/auth/logout", status_code=204)
async def logout(request: Request, auth_service: AppAuthServiceDep) -> Response:
    token = bearer_token(request)
    if token is not None:
        await auth_service.sign_out(token)
    return Response(status_code=204)
