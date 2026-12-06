import json

from fastapi import APIRouter, Depends, Request
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.db import get_session
from app.core.deps import Principal, require
from app.core.errors import AppError, AuthError
from app.modules.integrations import service
from app.modules.crm.service import get_lead_scoped
from app.modules.integrations.models import BotMessage, IntegrationEvent
from app.modules.support.schemas import MessageOut

router = APIRouter(prefix="/integrations", tags=["integrations"])

MAX_BODY = 1024 * 1024  # a lead event carries the chat history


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


@router.get("/bot/leads/{lead_id}/messages", response_model=list[MessageOut])
async def lead_messages(
    lead_id: int,
    principal: Principal = Depends(require("leads.view")),
    session: AsyncSession = Depends(get_session),
):
    """The bot conversation behind a lead, oldest first."""
    lead = await get_lead_scoped(session, principal, lead_id, "leads.view")
    if not lead.external_id or lead.external_source != service.SOURCE:
        return []
    rows = await session.scalars(
        select(BotMessage).where(BotMessage.conversation_id == lead.external_id).order_by(BotMessage.sent_at, BotMessage.id).limit(500)
    )
    return list(rows)
