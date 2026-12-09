import base64
import json
import time
from datetime import timedelta

from urllib.parse import quote

from fastapi import APIRouter, Depends, File, Form, Query, Request, Response, UploadFile
from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.db import get_session, utcnow
from app.core.deps import Principal, get_principal, require
from app.core.errors import AppError, AuthError, NotFound
from app.modules.auth.models import User
from app.modules.integrations import files, outbound, service
from app.modules.notifications.service import notify
from app.modules.crm.service import get_lead_scoped
from app.modules.audit.service import record
from app.modules.integrations.models import BotCommand, BotFile, BotMessage, IntegrationEvent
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
    return await files.messages_out(session, list(rows))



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
    location = data.location.model_dump() if data.location else None
    cmd = outbound.send_text(session, lead.external_id, data.text, await session.get(User, principal.id), location)
    await session.flush()
    record(session, actor_id=principal.id, action="lead.message", entity=lead, meta={"command_id": cmd.id})
    await session.commit()
    return {"ok": True, "command_id": cmd.id}


@router.post("/bot/leads/{lead_id}/files", status_code=202)
async def send_file_to_lead(
    lead_id: int,
    file: UploadFile = File(...),
    caption: str | None = Form(None, max_length=1000),
    kind: str | None = Form(None, pattern="^(voice|document|auto)$"),
    principal: Principal = Depends(require("leads.edit")),
    session: AsyncSession = Depends(get_session),
) -> dict:
    """A photo, video, voice message or file for the customer behind a bot lead."""
    lead = await get_lead_scoped(session, principal, lead_id, "leads.edit")
    if lead.external_source != service.SOURCE or not lead.external_id:
        raise AppError("This lead did not come from the bot", code="not_a_bot_lead")
    data = await file.read(files.MAX_SIZE + 1)
    cmd = await outbound.attach(session, lead.external_id, data, file.filename, file.content_type, caption, kind,
                                await session.get(User, principal.id))
    await session.flush()
    record(session, actor_id=principal.id, action="lead.file", entity=lead,
           meta={"command_id": cmd.id, "kind": cmd.payload["media"]["kind"]})
    await session.commit()
    return {"ok": True, "command_id": cmd.id}


@router.get("/files/{key}")
async def open_file(key: str, exp: int = Query(...), sig: str = Query(..., max_length=64),
                    session: AsyncSession = Depends(get_session)) -> Response:
    """A chat photo, voice message or file, through the signed link the chat gave the browser."""
    if not files.valid_key(key) or not files.link_ok(key, exp, sig):
        raise AuthError("Link expired", code="invalid_signature")
    row = await session.scalar(select(BotFile).where(BotFile.key == key))
    if row is None:
        raise NotFound("File not found", code="not_found")
    try:
        data = files.read(row)
    except OSError as exc:
        raise NotFound("File not found", code="not_found") from exc
    name = quote(row.name or f"{row.kind}-{row.key[:8]}")
    return Response(data, media_type=row.mime, headers={
        "Content-Disposition": f"inline; filename*=UTF-8''{name}",
        "Cache-Control": "private, max-age=3600",
        "X-Content-Type-Options": "nosniff",
    })


# ------------------------------------------------------------------ the bot pulls its work
MAX_SKEW = 300          # seconds a signed pull/ack stays valid
RESEND_AFTER = 120      # a command handed out but not acknowledged is handed out again
MAX_ATTEMPTS = 5


async def _signed(request: Request, max_body: int = 64 * 1024) -> dict:
    secret = get_settings().bot_webhook_secret
    if not secret:
        raise IntegrationDisabled("BOT_WEBHOOK_SECRET is not set")
    body = await request.body()
    if len(body) > max_body or not service.valid_signature(secret, body, request.headers.get("X-Cora-Signature")):
        raise AuthError("Bad signature", code="invalid_signature")
    try:
        data = json.loads(body)
        fresh = abs(time.time() - float(data.get("ts"))) < MAX_SKEW
    except (ValueError, TypeError, AttributeError) as exc:
        raise AppError("Bad body", code="bad_request") from exc
    if not fresh:
        raise AuthError("Stale request", code="invalid_signature")
    return data


@router.get("/commands/status")
async def command_status(
    ids: str = Query(..., max_length=400),
    principal: Principal = Depends(get_principal),
    session: AsyncSession = Depends(get_session),
) -> dict:
    """Where the caller's own messages to customers are: waiting, handed to the bot, delivered or failed."""
    wanted = [int(x) for x in ids.split(",") if x.strip().isdigit()][:50]
    rows = (await session.scalars(
        select(BotCommand).where(BotCommand.id.in_(wanted), BotCommand.created_by_id == principal.id)
    )).all() if wanted else []
    return {"items": [{"id": c.id, "status": c.status, "error": c.error} for c in rows]}


@router.post("/bot/staff-link")
async def staff_link(request: Request, session: AsyncSession = Depends(get_session)) -> dict:
    """A staff member opened t.me/<bot>?start=link_<token> and pressed Start: tie that Telegram to their account.
    Signed by the bot; the token is one-time, short-lived and stored only as a hash."""
    from app.modules.auth import security as sec
    from app.modules.auth.models import LoginChallenge

    data = await _signed(request)
    token, tg_id = str(data.get("token") or "")[:80], data.get("tg_id")
    try:
        tg_id = int(tg_id)
    except (TypeError, ValueError):
        return {"ok": False, "error": "bad_request"}
    ch = await session.get(LoginChallenge, sec.link_key(token), with_for_update=True) if token else None
    if ch is None or ch.purpose != "tglink" or ch.used_at is not None or ch.expires_at < utcnow():
        return {"ok": False, "error": "expired"}
    user = await session.get(User, ch.user_id, with_for_update=True)
    if user is None or not user.is_active:
        return {"ok": False, "error": "expired"}
    lang = user.language
    if user.tg_id:
        ch.used_at = utcnow()
        await session.commit()
        return {"ok": user.tg_id == tg_id, "error": None if user.tg_id == tg_id else "already", "lang": lang}
    if await session.scalar(select(User.id).where(User.tg_id == tg_id, User.id != user.id)):
        return {"ok": False, "error": "taken", "lang": lang}
    ch.used_at = utcnow()
    user.tg_id = tg_id
    uname = str(data.get("username") or "")[:64]
    record(session, actor_id=user.id, action="auth.telegram_linked", entity=user,
           meta={"username": uname or None, "via": "bot"})
    await sec.alert_superadmins(
        session, type="security.telegram_linked", exclude=user.id, entity_id=user.id,
        title="Сотрудник привязал Telegram", body=f"{user.full_name} → Telegram{' @' + uname if uname else ''}",
        params={"name": user.full_name, "username": uname})
    await session.commit()
    return {"ok": True, "name": user.full_name, "lang": lang,
            "text": sec.LINKED_TEXTS.get(lang, sec.LINKED_TEXTS["ru"]).format(name=user.full_name)}


@router.post("/bot/staff/payment")
async def staff_payment(request: Request, session: AsyncSession = Depends(get_session)) -> dict:
    """A message (text, receipt photo or a button press) from a linked staff member's private chat with the bot.
    Signed by the bot. Answers {staff: false} for everyone else, so the bot carries on as usual."""
    from app.modules.integrations import staff_pay

    data = await _signed(request, max_body=14 * 1024 * 1024)
    return await staff_pay.handle(session, data)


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
        if cmd.action == "staff_dm":  # a login code: never keep it once the bot has it
            cmd.payload = {"tg_id": (cmd.payload or {}).get("tg_id"), "text": "[redacted]"}
        if r.get("ok"):
            cmd.status = "done"
        elif cmd.action == "staff_dm":
            cmd.status, cmd.error = "failed", str(r.get("error") or "")[:200]
        else:
            cmd.status, cmd.error = "failed", str(r.get("error") or "")[:200]
            if cmd.created_by_id:
                await notify(session, user_id=cmd.created_by_id, type="bot.send_failed",
                             title=f"Mijozga yetkazilmadi (#{cmd.conversation_id}): {cmd.error}",
                             params={"name": f"#{cmd.conversation_id}", "error": cmd.error})
        done += 1
    await session.commit()
    return {"ok": True, "acknowledged": done}


# ------------------------------------------------------------------ files between the bot and the Hub
@router.post("/bot/files/pull")
async def bot_pull_file(request: Request, session: AsyncSession = Depends(get_session)) -> Response:
    """The bot fetches a file staff attached here, to send it to the customer."""
    data = await _signed(request)
    key = files.valid_key(data.get("key"))
    row = await session.scalar(select(BotFile).where(BotFile.key == key)) if key else None
    if row is None:
        raise NotFound("File not found", code="not_found")
    try:
        return Response(files.read(row), media_type=row.mime)
    except OSError as exc:
        raise NotFound("File not found", code="not_found") from exc


@router.post("/bot/files")
async def bot_push_file(request: Request, session: AsyncSession = Depends(get_session)) -> dict:
    """A photo, voice message, video or file the customer sent in the bot (its chat line names it by key)."""
    data = await _signed(request, max_body=files.MAX_SIZE * 4 // 3 + 64 * 1024)
    key = files.valid_key(data.get("key"))
    conv = str(data.get("conversation_id") or "")[:64]
    if not key or not conv:
        raise AppError("Bad body", code="bad_request")
    try:
        raw = base64.b64decode(str(data.get("data") or ""), validate=True)
    except (ValueError, TypeError) as exc:
        raise AppError("Bad body", code="bad_request") from exc
    name = str(data.get("name") or "")[:200] or None
    mime = files.guess_mime(name, str(data.get("mime") or "") or None)
    kind = str(data.get("kind") or "")
    row = await files.save(session, raw, conversation_id=conv, kind=kind if kind in files.KINDS else files.kind_for(mime, name),
                           mime=mime, name=name, direction="in", key=key)
    await session.commit()
    return {"ok": True, "key": row.key}
