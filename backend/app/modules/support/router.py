"""Support tickets: problems customers report through the Cora AI bot.

Each admin sees the tickets they are responsible for; whoever has the `all`
scope (the superadmin always) sees every ticket.
"""

from fastapi import APIRouter, Depends, File, Form, Query, UploadFile
from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db import get_session, utcnow
from app.core.deps import Principal, require, scope_filter
from app.core.errors import NotFound
from app.core.schemas import Page, Pagination
from app.modules.audit.service import record, snapshot
from app.modules.customers.models import Customer
from app.modules.customers.service import ensure_user
from app.modules.auth.models import User
from app.modules.integrations import files, outbound
from app.modules.integrations.models import BotMessage
from app.modules.notifications.service import notify
from app.modules.support import schemas as s
from app.modules.support.models import TICKET_STATUSES, SupportTicket

router = APIRouter(prefix="/support", tags=["support"])


def _visible(principal: Principal, permission: str = "support.view"):
    return scope_filter(principal, permission, SupportTicket.responsible_id)


async def _get(session: AsyncSession, principal: Principal, ticket_id: int, permission: str, lock: bool = False) -> SupportTicket:
    stmt = select(SupportTicket).where(SupportTicket.id == ticket_id, _visible(principal, permission))
    if lock:
        stmt = stmt.with_for_update()
    ticket = await session.scalar(stmt)
    if ticket is None:
        raise NotFound("Ticket not found", code="ticket_not_found")
    return ticket


async def _out(session: AsyncSession, ticket: SupportTicket) -> s.TicketOut:
    name = await session.scalar(select(Customer.business_name).where(Customer.id == ticket.customer_id)) if ticket.customer_id else None
    return s.TicketOut.model_validate(ticket).model_copy(update={"customer_name": name})


@router.get("", response_model=Page[s.TicketOut])
async def list_tickets(
    status: str | None = Query(None, pattern="^(open|in_progress|resolved|closed|active)$"),
    q: str | None = Query(None, max_length=100),
    responsible_id: int | None = None,
    page: Pagination = Depends(),
    principal: Principal = Depends(require("support.view")),
    session: AsyncSession = Depends(get_session),
):
    stmt = (
        select(SupportTicket, Customer.business_name)
        .outerjoin(Customer, Customer.id == SupportTicket.customer_id)
        .where(_visible(principal))
    )
    if status == "active":
        stmt = stmt.where(SupportTicket.status.in_(("open", "in_progress")))
    elif status:
        stmt = stmt.where(SupportTicket.status == status)
    if responsible_id:
        stmt = stmt.where(SupportTicket.responsible_id == responsible_id)
    if q:
        like = f"%{q.strip()}%"
        stmt = stmt.where(or_(SupportTicket.title.ilike(like), SupportTicket.phone.ilike(like), SupportTicket.problem.ilike(like)))
    total = await session.scalar(select(func.count()).select_from(stmt.order_by(None).subquery()))
    stmt = stmt.order_by(
        (SupportTicket.status.in_(("open", "in_progress"))).desc(),
        func.coalesce(SupportTicket.last_message_at, SupportTicket.updated_at).desc(),
    )
    rows = (await session.execute(stmt.limit(page.limit).offset(page.offset))).all()
    items = [s.TicketOut.model_validate(t).model_copy(update={"customer_name": n}) for t, n in rows]
    return {"items": items, "total": total or 0, "limit": page.limit, "offset": page.offset}


@router.get("/counts")
async def ticket_counts(
    principal: Principal = Depends(require("support.view")), session: AsyncSession = Depends(get_session)
) -> dict:
    rows = (await session.execute(
        select(SupportTicket.status, func.count()).where(_visible(principal)).group_by(SupportTicket.status)
    )).all()
    counts = {k: 0 for k in TICKET_STATUSES}
    counts.update({k: n for k, n in rows})
    counts["active"] = counts["open"] + counts["in_progress"]
    return counts


@router.get("/{ticket_id}", response_model=s.TicketOut)
async def get_ticket(
    ticket_id: int, principal: Principal = Depends(require("support.view")), session: AsyncSession = Depends(get_session)
):
    return await _out(session, await _get(session, principal, ticket_id, "support.view"))


@router.get("/{ticket_id}/messages", response_model=list[s.MessageOut])
async def ticket_messages(
    ticket_id: int, principal: Principal = Depends(require("support.view")), session: AsyncSession = Depends(get_session)
):
    ticket = await _get(session, principal, ticket_id, "support.view")
    rows = await session.scalars(
        select(BotMessage).where(BotMessage.conversation_id == ticket.conversation_id)
        .order_by(BotMessage.sent_at, BotMessage.id).limit(500)
    )
    return await files.messages_out(session, list(rows))


@router.patch("/{ticket_id}", response_model=s.TicketOut)
async def update_ticket(
    ticket_id: int,
    data: s.TicketUpdate,
    principal: Principal = Depends(require("support.manage")),
    session: AsyncSession = Depends(get_session),
):
    ticket = await _get(session, principal, ticket_id, "support.manage", lock=True)
    before = snapshot(ticket)
    if data.status and data.status != ticket.status:
        old = ticket.status
        ticket.status = data.status
        ticket.resolved_at = utcnow() if data.status in ("resolved", "closed") else None
        await outbound.ticket_changed(session, ticket, old, await session.get(User, principal.id))
    if data.responsible_id and data.responsible_id != ticket.responsible_id:
        await ensure_user(session, data.responsible_id)
        ticket.responsible_id = data.responsible_id
        if data.responsible_id != principal.id:
            await notify(session, user_id=data.responsible_id, type="support.assigned", title=f"Sizga muammo berildi: {ticket.title}",
                         params={"name": ticket.title}, entity_type="support", entity_id=ticket.id)
    record(session, actor_id=principal.id, action="support.update", entity=ticket, before=before, after=snapshot(ticket))
    await session.commit()
    return await _out(session, ticket)


@router.post("/{ticket_id}/send", status_code=202)
async def send_to_customer(
    ticket_id: int,
    data: s.SendIn,
    principal: Principal = Depends(require("support.manage")),
    session: AsyncSession = Depends(get_session),
) -> dict:
    """Write to the customer: the bot delivers it in a few seconds."""
    ticket = await _get(session, principal, ticket_id, "support.manage")
    location = data.location.model_dump() if data.location else None
    cmd = outbound.send_text(session, ticket.conversation_id, data.text, await session.get(User, principal.id), location)
    await session.flush()
    record(session, actor_id=principal.id, action="support.message", entity=ticket, meta={"command_id": cmd.id})
    await session.commit()
    return {"ok": True, "command_id": cmd.id}


@router.post("/{ticket_id}/files", status_code=202)
async def send_file_to_customer(
    ticket_id: int,
    file: UploadFile = File(...),
    caption: str | None = Form(None, max_length=1000),
    kind: str | None = Form(None, pattern="^(voice|document|auto)$"),
    principal: Principal = Depends(require("support.manage")),
    session: AsyncSession = Depends(get_session),
) -> dict:
    """A photo, video, voice message or file for the customer: the bot delivers it in a few seconds."""
    ticket = await _get(session, principal, ticket_id, "support.manage")
    data = await file.read(files.MAX_SIZE + 1)
    cmd = await outbound.attach(session, ticket.conversation_id, data, file.filename, file.content_type, caption, kind,
                                await session.get(User, principal.id))
    await session.flush()
    record(session, actor_id=principal.id, action="support.file", entity=ticket,
           meta={"command_id": cmd.id, "kind": cmd.payload["media"]["kind"]})
    await session.commit()
    return {"ok": True, "command_id": cmd.id}
