import json
import time
from datetime import timedelta

from fastapi import APIRouter, Depends, Request
from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.db import get_session, utcnow
from app.core.deps import Principal, require
from app.core.errors import AppError, AuthError
from app.modules.auth.models import User
from app.modules.integrations import outbound, service
from app.modules.notifications.service import notify
from app.modules.crm.service import get_lead_scoped
from app.modules.audit.service import record
from app.modules.integrations.models import BotCommand, BotMessage, IntegrationEvent
from app.modules.support.schemas import MessageOut, SendIn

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



@router.post("/bot/leads/{lead_id}/send", status_code=202)
async def send_to_lead(
    lead_id: int,
    data: SendIn,
    principal: Principal = Depends(require("leads.edit")),
    session: AsyncSession = Depends(get_session),
) -> dict:
    """Write to the customer behind a bot lead: the bot delivers it in a few seconds."""
    lead = await get_lead_scoped(session, principal, lead_id, "leads.edit")
    if lead.external_source != service.SOURCE or not lead.external_id:
        raise AppError("This lead did not come from the bot", code="not_a_bot_lead")
    cmd = outbound.send_text(session, lead.external_id, data.text, await session.get(User, principal.id))
    await session.flush()
    record(session, actor_id=principal.id, action="lead.message", entity=lead, meta={"command_id": cmd.id})
    await session.commit()
    return {"ok": True, "command_id": cmd.id}


# ------------------------------------------------------------------ the bot pulls its work
MAX_SKEW = 300          # seconds a signed pull/ack stays valid
RESEND_AFTER = 120      # a command handed out but not acknowledged is handed out again
MAX_ATTEMPTS = 5


async def _signed(request: Request) -> dict:
    secret = get_settings().bot_webhook_secret
    if not secret:
        raise IntegrationDisabled("BOT_WEBHOOK_SECRET is not set")
    body = await request.body()
    if len(body) > 64 * 1024 or not service.valid_signature(secret, body, request.headers.get("X-Cora-Signature")):
        raise AuthError("Bad signature", code="invalid_signature")
    try:
        data = json.loads(body)
        fresh = abs(time.time() - float(data.get("ts"))) < MAX_SKEW
    except (ValueError, TypeError, AttributeError) as exc:
        raise AppError("Bad body", code="bad_request") from exc
    if not fresh:
        raise AuthError("Stale request", code="invalid_signature")
    return data


@router.post("/bot/commands/pull")
async def pull_commands(request: Request, session: AsyncSession = Depends(get_session)) -> dict:
    await _signed(request)
    now = utcnow()
    rows = (await session.scalars(
        select(BotCommand)
        .where(or_(BotCommand.status == "pending",
                   (BotCommand.status == "sent") & (BotCommand.sent_at < now - timedelta(seconds=RESEND_AFTER))))
        .where(BotCommand.attempts < MAX_ATTEMPTS)
        .order_by(BotCommand.id).limit(20).with_for_update(skip_locked=True)
    )).all()
    for cmd in rows:
        cmd.status, cmd.sent_at, cmd.attempts = "sent", now, cmd.attempts + 1
    await session.commit()
    return {"commands": [{"id": c.id, "conversation_id": c.conversation_id, "action": c.action, "payload": c.payload}
                         for c in rows]}


@router.post("/bot/commands/ack")
async def ack_commands(request: Request, session: AsyncSession = Depends(get_session)) -> dict:
    data = await _signed(request)
    done = 0
    for r in (data.get("results") or [])[:100]:
        if not isinstance(r, dict):
            continue
        cmd = await session.get(BotCommand, r.get("id"))
        if cmd is None or cmd.status in ("done", "failed"):
            continue
        cmd.done_at = utcnow()
        if r.get("ok"):
            cmd.status = "done"
        else:
            cmd.status, cmd.error = "failed", str(r.get("error") or "")[:200]
            if cmd.created_by_id:
                await notify(session, user_id=cmd.created_by_id, type="bot.send_failed",
                             title=f"Mijozga yetkazilmadi (#{cmd.conversation_id}): {cmd.error}",
                             params={"name": f"#{cmd.conversation_id}", "error": cmd.error})
        done += 1
    await session.commit()
    return {"ok": True, "acknowledged": done}
