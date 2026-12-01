"""Notifications to the installed app (Web Push): the app subscribes, unsubscribes and asks for a test."""

from __future__ import annotations

from fastapi import APIRouter, Response

from vocab_bot.services import InvalidSubscription, PushService
from vocab_bot.webapi.deps import ApiError, CurrentUser, PushServiceDep
from vocab_bot.webapi.schemas import PushSubscriptionIn, PushTestResponse, PushUnsubscribe

router = APIRouter()


def _require(push_service: PushService | None) -> PushService:
    if push_service is None:
        raise ApiError(404, "push_disabled", "this deployment does not send notifications")
    return push_service


@router.put("/push/subscription", status_code=204)
async def subscribe(body: PushSubscriptionIn, user: CurrentUser, push_service: PushServiceDep) -> Response:
    try:
        await _require(push_service).subscribe(
            user_id=user.telegram_id, endpoint=body.endpoint, p256dh=body.keys.p256dh, auth=body.keys.auth
        )
    except InvalidSubscription as exc:
        raise ApiError(422, "invalid_subscription", str(exc)) from exc
    return Response(status_code=204)


@router.delete("/push/subscription", status_code=204)
async def unsubscribe(body: PushUnsubscribe, user: CurrentUser, push_service: PushServiceDep) -> Response:
    await _require(push_service).unsubscribe(user_id=user.telegram_id, endpoint=body.endpoint)
    return Response(status_code=204)


@router.post("/push/test", response_model=PushTestResponse)
async def send_test(user: CurrentUser, push_service: PushServiceDep) -> PushTestResponse:
    return PushTestResponse(delivered=await _require(push_service).send_test(user))
