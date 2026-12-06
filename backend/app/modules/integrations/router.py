import json

from fastapi import APIRouter, Depends, Request
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.db import get_session
from app.core.deps import Principal, require
from app.core.errors import AppError, AuthError
from app.modules.integrations import service
from app.modules.integrations.models import IntegrationEvent

router = APIRouter(prefix="/integrations", tags=["integrations"])

MAX_BODY = 256 * 1024


class IntegrationDisabled(AppError):
    status_code = 503
    code = "integration_disabled"


@router.post("/bot/webhook")
async def bot_webhook(request: Request, session: AsyncSession = Depends(get_session)) -> dict:
    """Receives lead events from the Cora AI Telegram bot (its CRM_WEBHOOK_URL)."""
    secret = get_settings().bot_webhook_secret
    if not secret:
        raise IntegrationDisabled("BOT_WEBHOOK_SECRET is not set")
    body = await request.body()
    if len(body) > MAX_BODY:
        raise AppError("Payload too large", code="bad_request")
    if not service.valid_signature(secret, body, request.headers.get("X-Cora-Signature")):
        raise AuthError("Bad signature", code="invalid_signature")
    try:
        payload = json.loads(body)
    except ValueError as exc:
        raise AppError("Body is not JSON", code="bad_request") from exc
    if not isinstance(payload, dict):
        raise AppError("Body must be an object", code="bad_request")
    event = str(request.headers.get("X-Cora-Event") or payload.get("event") or "")[:64]
    return await service.receive(session, event, payload)


@router.get("/bot/status")
async def bot_status(
    _: Principal = Depends(require("settings.manage")), session: AsyncSession = Depends(get_session)
) -> dict:
    total = await session.scalar(
        select(func.count()).select_from(IntegrationEvent).where(IntegrationEvent.source == service.SOURCE)
    )
    last = await session.scalar(
        select(func.max(IntegrationEvent.received_at)).where(IntegrationEvent.source == service.SOURCE)
    )
    return {
        "configured": bool(get_settings().bot_webhook_secret),
        "path": "/api/v1/integrations/bot/webhook",
        "events_received": total or 0,
        "last_event_at": last,
    }
