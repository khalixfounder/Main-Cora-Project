"""Chats: every bot conversation in one place, with who said what.

A conversation is visible when its support ticket or its lead is: an admin sees
the chats of their own tickets and leads, the superadmin (scope `all`) sees
every chat. Staff can answer from here: text, photos, voice, files, locations.
"""

from fastapi import APIRouter, Depends, File, Form, Query, UploadFile
from sqlalchemy import and_, exists, false, func, or_, select, true
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db import get_session, utcnow
from app.core.deps import Principal, get_principal, scope_filter
from app.core.errors import AppError, NotFound, PermissionDenied
from app.core.query import like
from app.modules.audit.service import record
from app.modules.auth.models import User
from app.modules.crm.models import Lead, PipelineStage
from app.modules.integrations import channels, files, meta, outbound
from app.modules.integrations.models import BotMessage
from app.modules.support.models import SupportTicket
from app.modules.support.schemas import MessageOut, SendIn

router = APIRouter(prefix="/chats", tags=["chats"])
SOURCE = "cora_bot"
# Leads whose conversation lives in the Hub: the Telegram bot and Instagram (Direct, comments).
CHAT_SOURCES = ("cora_bot", "instagram")


def _ticket_of(conv, principal: Principal, code: str):
    return exists().where(SupportTicket.conversation_id == conv,
                          scope_filter(principal, code, SupportTicket.responsible_id))


def _lead_of(conv, principal: Principal, code: str):
    return exists().where(Lead.external_source.in_(CHAT_SOURCES), Lead.external_id == conv,
                          scope_filter(principal, code, Lead.responsible_id, Lead.region))


def _visible(conv, principal: Principal, write: bool = False):
    """The conversation belongs to a ticket or a lead the caller may see (or answer, with write)."""
    ticket_code, lead_code = ("support.manage", "leads.edit") if write else ("support.view", "leads.view")
    conds = []
    if principal.has(ticket_code):
        conds.append(_ticket_of(conv, principal, ticket_code))
    if principal.has(lead_code):
        conds.append(_lead_of(conv, principal, lead_code))
    return or_(*conds) if conds else false()


def _require_any(principal: Principal = Depends(get_principal)) -> Principal:
    if not (principal.has("support.view") or principal.has("leads.view")):
        raise PermissionDenied("No access to chats", code="forbidden")
    return principal


@router.get("")
async def list_chats(
    q: str | None = Query(None, max_length=200),
    kind: str = Query("all", pattern="^(all|support|lead)$"),
    responsible_id: int | None = None,
    limit: int = Query(40, ge=1, le=100),
    offset: int = Query(0, ge=0),
    principal: Principal = Depends(_require_any),
    session: AsyncSession = Depends(get_session),
) -> dict:
    last = (
        select(BotMessage.conversation_id, BotMessage.text, BotMessage.role, BotMessage.sent_at, BotMessage.file_key)
        .distinct(BotMessage.conversation_id)
        .order_by(BotMessage.conversation_id, BotMessage.sent_at.desc(), BotMessage.id.desc())
        .subquery()
    )
    agg = (
        select(BotMessage.conversation_id.label("cid"), func.count().label("n"),
               func.count(BotMessage.file_key).label("media"), func.min(BotMessage.sent_at).label("first_at"))
        .group_by(BotMessage.conversation_id).subquery()
    )
    conv = last.c.conversation_id
    where = [_visible(conv, principal)]
    if kind == "support":
        where.append(exists().where(SupportTicket.conversation_id == conv))
    elif kind == "lead":
        where.append(exists().where(Lead.external_source.in_(CHAT_SOURCES), Lead.external_id == conv))
    if responsible_id:
        where.append(or_(
            exists().where(SupportTicket.conversation_id == conv, SupportTicket.responsible_id == responsible_id),
            exists().where(Lead.external_source.in_(CHAT_SOURCES), Lead.external_id == conv, Lead.responsible_id == responsible_id),
        ))
    if q and q.strip():
        p = like(q.strip())
        where.append(or_(
            exists().where(BotMessage.conversation_id == conv, BotMessage.text.ilike(p)),
            exists().where(SupportTicket.conversation_id == conv, or_(
                SupportTicket.title.ilike(p), SupportTicket.contact_name.ilike(p), SupportTicket.phone.ilike(p),
                SupportTicket.problem.ilike(p))),
            exists().where(Lead.external_source.in_(CHAT_SOURCES), Lead.external_id == conv, or_(
                Lead.title.ilike(p), Lead.contact_name.ilike(p), Lead.phone.ilike(p))),
        ))
    base = select(last, agg.c.n, agg.c.media, agg.c.first_at).join(agg, agg.c.cid == conv).where(and_(*where))
    total = await session.scalar(select(func.count()).select_from(base.subquery())) or 0
    rows = (await session.execute(base.order_by(last.c.sent_at.desc()).limit(limit).offset(offset))).all()
    items = await _describe(session, rows)
    return {"items": items, "total": total, "limit": limit, "offset": offset}


async def _describe(session: AsyncSession, rows) -> list[dict]:
    """Name, phone, ticket, lead and the operators of each conversation."""
    convs = [r.conversation_id for r in rows]
    if not convs:
        return []
    tickets = {t.conversation_id: t for t in await session.scalars(
        select(SupportTicket).where(SupportTicket.conversation_id.in_(convs)))}
    leads: dict[str, Lead] = {}
    stages: dict[int, PipelineStage] = {}
    for lead in await session.scalars(
        select(Lead).where(Lead.external_source.in_(CHAT_SOURCES), Lead.external_id.in_(convs)).order_by(Lead.id)
    ):
        leads[lead.external_id] = lead
    if leads:
        stages = {s.id: s for s in await session.scalars(
            select(PipelineStage).where(PipelineStage.id.in_({l.stage_id for l in leads.values()})))}
    authors: dict[str, list[str]] = {}
    for cid, author in (await session.execute(
        select(BotMessage.conversation_id, BotMessage.author)
        .where(BotMessage.conversation_id.in_(convs), BotMessage.author.is_not(None))
        .group_by(BotMessage.conversation_id, BotMessage.author)
    )).all():
        authors.setdefault(cid, []).append(author)

    out = []
    for r in rows:
        t, l = tickets.get(r.conversation_id), leads.get(r.conversation_id)
        bot = ((l.extra if l else None) or (t.extra if t else None) or {}).get("bot") or {}
        staff = set(authors.get(r.conversation_id, []))
        for name in (t.manager_name if t else None, bot.get("manager")):
            if name:
                staff.add(name)
        out.append({
            "conversation_id": r.conversation_id,
            "name": (l.title if l else None) or (t.contact_name if t else None) or (t.title if t else None) or f"#{r.conversation_id}",
            "phone": (l.phone if l else None) or (t.phone if t else None),
            "channel": (t.channel if t else None) or bot.get("channel")
            or (l.source if l is not None and l.external_source == "instagram" else None) or "telegram",
            "language": bot.get("language"),
            "last_text": r.text, "last_role": r.role, "last_at": r.sent_at, "last_file": bool(r.file_key),
            "first_at": r.first_at, "count": r.n, "media": r.media,
            "responsible_id": (t.responsible_id if t else None) or (l.responsible_id if l else None),
            "ticket": {"id": t.id, "status": t.status, "problem": t.problem} if t else None,
            "lead": {"id": l.id, "status": l.status, "stage": stages[l.stage_id].name if l.stage_id in stages else None} if l else None,
            "rating": bot.get("rating"),
            "staff": sorted(staff),
        })
    return out


async def _conversation(session: AsyncSession, principal: Principal, conv: str, write: bool = False):
    ok = await session.scalar(select(_visible(conv, principal, write)))
    if not ok:
        if write and await session.scalar(select(_visible(conv, principal))):
            raise PermissionDenied("You can't answer in this chat", code="forbidden")
        raise NotFound("Chat not found", code="not_found")


@router.get("/{conv}")
async def get_chat(conv: str, principal: Principal = Depends(_require_any), session: AsyncSession = Depends(get_session)) -> dict:
    await _conversation(session, principal, conv)
    last = (
        select(BotMessage.conversation_id, BotMessage.text, BotMessage.role, BotMessage.sent_at, BotMessage.file_key)
        .where(BotMessage.conversation_id == conv).order_by(BotMessage.sent_at.desc(), BotMessage.id.desc()).limit(1).subquery()
    )
    agg = (select(func.count().label("n"), func.count(BotMessage.file_key).label("media"), func.min(BotMessage.sent_at).label("first_at"))
           .where(BotMessage.conversation_id == conv).subquery())
    row = (await session.execute(
        select(last, agg.c.n, agg.c.media, agg.c.first_at).select_from(last.join(agg, true()))
    )).first()
    if row is None:
        raise NotFound("Chat not found", code="not_found")
    chat = (await _describe(session, [row]))[0]
    chat["can_write"] = bool(await session.scalar(select(_visible(conv, principal, write=True))))
    chat["problems"] = await _problems(session, principal, conv, chat.get("phone"))
    return chat


async def _problems(session: AsyncSession, principal: Principal, conv: str, phone: str | None) -> list[dict]:
    """Every problem this customer reported: this chat's ticket plus tickets from the same phone."""
    if not principal.has("support.view"):
        return []
    match = [SupportTicket.conversation_id == conv]
    digits = "".join(ch for ch in phone or "" if ch.isdigit())
    if len(digits) >= 7:
        match.append(func.regexp_replace(SupportTicket.phone, r"\D", "", "g").like(f"%{digits[-9:]}"))
    rows = await session.scalars(
        select(SupportTicket)
        .where(or_(*match), scope_filter(principal, "support.view", SupportTicket.responsible_id))
        .order_by(SupportTicket.created_at.desc()).limit(50)
    )
    return [{"id": t.id, "status": t.status, "title": t.title, "problem": t.problem, "created_at": t.created_at,
             "resolved_at": t.resolved_at, "same_chat": t.conversation_id == conv} for t in rows]


@router.get("/{conv}/messages", response_model=list[MessageOut])
async def chat_messages(conv: str, principal: Principal = Depends(_require_any), session: AsyncSession = Depends(get_session)):
    await _conversation(session, principal, conv)
    rows = await session.scalars(
        select(BotMessage).where(BotMessage.conversation_id == conv).order_by(BotMessage.sent_at, BotMessage.id).limit(2000)
    )
    return await files.messages_out(session, list(rows))


@router.post("/{conv}/send", status_code=202)
async def chat_send(conv: str, data: SendIn, principal: Principal = Depends(_require_any),
                    session: AsyncSession = Depends(get_session)) -> dict:
    await _conversation(session, principal, conv, write=True)
    if conv.startswith(("ig:", "igc:")):
        return await _send_instagram(session, principal, conv, data)
    location = data.location.model_dump() if data.location else None
    cmd = outbound.send_text(session, conv, data.text, await session.get(User, principal.id), location)
    await session.flush()
    record(session, actor_id=principal.id, action="chat.message", entity_type="chat", entity_id=conv,
           meta={"command_id": cmd.id})
    await session.commit()
    return {"ok": True, "command_id": cmd.id}


@router.post("/{conv}/files", status_code=202)
async def chat_file(
    conv: str,
    file: UploadFile = File(...),
    caption: str | None = Form(None, max_length=1000),
    kind: str | None = Form(None, pattern="^(voice|document|auto)$"),
    principal: Principal = Depends(_require_any),
    session: AsyncSession = Depends(get_session),
) -> dict:
    await _conversation(session, principal, conv, write=True)
    if conv.startswith(("ig:", "igc:")):
        raise ChannelRefused("Instagram chats take text only for now", code="instagram_text_only")
    data = await file.read(files.MAX_SIZE + 1)
    cmd = await outbound.attach(session, conv, data, file.filename, file.content_type, caption, kind,
                                await session.get(User, principal.id))
    await session.flush()
    record(session, actor_id=principal.id, action="chat.file", entity_type="chat", entity_id=conv,
           meta={"command_id": cmd.id, "kind": cmd.payload["media"]["kind"]})
    await session.commit()
    return {"ok": True, "command_id": cmd.id}


class ChannelRefused(AppError):
    status_code = 422


class ChannelDown(AppError):
    status_code = 502
    code = "channel_failed"


async def _send_instagram(session: AsyncSession, principal: Principal, conv: str, data: SendIn) -> dict:
    """Instagram answers go straight to the Graph API (no bot in between): sent, or an error now."""
    text = (data.text or "").strip()
    if not text or data.location:
        raise ChannelRefused("Instagram chats take text only for now", code="instagram_text_only")
    acc = await channels.account(session, "meta")
    if not acc.enabled:
        raise ChannelRefused("Instagram integration is off", code="integration_disabled")
    lead = await session.scalar(select(Lead).where(Lead.external_source == "instagram", Lead.external_id == conv))
    user = await session.get(User, principal.id)
    try:
        sent = await meta.send(acc, conv, text, lead)
    except channels.ChannelError as exc:
        channels.failed(acc, f"send: {exc}")
        await session.commit()
        raise ChannelDown(f"Instagram: {exc}") from exc
    mid = str(sent.get("message_id") or sent.get("id") or f"{principal.id}:{utcnow().timestamp()}")
    await channels.store_line(session, conv, "assistant", f"[manager] {text}", key=f"ig:{mid}",
                              author=user.full_name if user else None)
    if lead is not None:
        lead.last_touch_at = utcnow()
    record(session, actor_id=principal.id, action="chat.message", entity_type="chat", entity_id=conv,
           meta={"channel": "instagram"})
    await session.commit()
    return {"ok": True, "command_id": None, "delivered": True}
