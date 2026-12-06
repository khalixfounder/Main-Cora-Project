"""Cora AI Telegram bot -> Cora Hub.

The bot (github.com/khalixfounder/Cora_tj_bot) sends everything to its
universal webhook (`CRM_WEBHOOK_URL`) as JSON signed with HMAC-SHA256
(`X-Cora-Signature: sha256=<hex>`):

- lead events: a sales conversation becomes one lead, a "🆘 Muammo" problem
  report (`kind: support`) becomes one support ticket; later events update it;
- `lead.message`: each new line of a conversation (chat history);
- `bot.notice`: every alert the bot sent to the managers' Telegram chats.

Bot alerts go to the responsible admin and to every superadmin.
"""

import hashlib
import hmac
from datetime import datetime, timedelta, timezone
from typing import Any

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.integrations.files import valid_key
from app.core.db import utcnow
from app.modules.audit.service import record, snapshot
from app.modules.auth.models import User
from app.modules.crm.models import Lead, Task
from app.modules.crm.service import add_event, apply_stage, change_stage, default_pipeline, first_stage
from app.modules.customers.models import Customer
from app.modules.integrations.models import BotMessage, IntegrationEvent
from app.modules.notifications.service import notify, notify_many
from app.modules.settings.service import get_value
from app.modules.support.models import SupportTicket

SOURCE = "cora_bot"
CHANNEL_SOURCES = {"telegram", "instagram", "messenger"}
# Once a manager has picked the lead up in the bot, the "call them" reminder is done.
CALL_DONE_EVENTS = {"lead.claimed", "lead.contacted", "lead.done", "lead.won", "lead.lost", "lead.rejected"}
CLOSED_EVENTS = {"lead.won", "lead.lost", "lead.rejected"}


def valid_signature(secret: str, body: bytes, header: str | None) -> bool:
    if not secret or not header:
        return False
    expected = "sha256=" + hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, header.strip())


def _clip(value: Any, n: int) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    return text[:n] or None


async def _responsible(session: AsyncSession) -> int | None:
    """Setting `bot_responsible_id`, else the first active superadmin."""
    uid = await get_value(session, "bot_responsible_id")
    if uid:
        user = await session.get(User, int(uid))
        if user is not None and user.is_active:
            return user.id
    return await session.scalar(
        select(User.id).where(User.is_active.is_(True), User.is_superadmin.is_(True)).order_by(User.id)
    )


def _summary(payload: dict) -> dict:
    """The parts of the bot's audit worth showing on the lead card."""
    order = payload.get("order") or {}
    audit = payload.get("audit") or {}
    cal = payload.get("calendar") or {}
    manager = payload.get("manager") or {}
    return {
        "conversation_id": payload.get("conversation_id"),
        "conversation_url": payload.get("conversation_url"),
        "tier": order.get("tier"),
        "score": order.get("score"),
        "package": order.get("package"),
        "budget_usd": order.get("budget_range_usd"),
        "budget_exact_usd": order.get("budget_exact_usd"),
        "modules": order.get("recommended_modules_names") or [],
        "tags": order.get("tags") or [],
        "pains": audit.get("pains") or [],
        "goal": audit.get("goal"),
        "urgency": audit.get("urgency"),
        "branches": audit.get("branches"),
        "employees": audit.get("employees"),
        "current_system": audit.get("current_system"),
        "warehouses": audit.get("warehouses"),
        "sku_count": audit.get("sku_count"),
        "decision_maker": audit.get("decision_maker"),
        "maturity": audit.get("maturity_index"),
        "goal_confirmed": audit.get("goal_confirmed"),
        "psycho": audit.get("psycho"),
        "annual_loss": audit.get("annual_loss_somoni_display"),
        "base_gain": audit.get("base_gain_somoni_display"),
        "sector": (payload.get("customer") or {}).get("sector"),
        "city": (payload.get("customer") or {}).get("city"),
        "instagram": (payload.get("customer") or {}).get("instagram_url"),
        "lead_status": payload.get("lead_status"),
        "kind": payload.get("kind") or "lead",
        "rating": (payload.get("service") or {}).get("rating"),
        "rating_reason": (payload.get("service") or {}).get("reason"),
        "rated_staff": (payload.get("service") or {}).get("staff_name"),
        "demo": cal.get("demo_text"),
        "demo_iso": cal.get("demo_iso"),
        "language": (payload.get("customer") or {}).get("language"),
        "channel": (payload.get("customer") or {}).get("channel"),
        "manager": manager.get("name"),
    }


async def _recipients(session: AsyncSession, primary_id: int | None) -> list[int]:
    """The responsible admin plus every active superadmin: the owner sees everything."""
    ids = set(await session.scalars(select(User.id).where(User.is_active.is_(True), User.is_superadmin.is_(True))))
    if primary_id:
        ids.add(primary_id)
    return sorted(ids)


async def _user_by_tg(session: AsyncSession, manager: Any) -> User | None:
    """The Hub admin whose Telegram ID is the manager who acted in the bot."""
    try:
        tg_id = int((manager or {}).get("id"))
    except (TypeError, ValueError):
        return None
    return await session.scalar(select(User).where(User.tg_id == tg_id, User.is_active.is_(True)))


def _epoch(value: Any) -> datetime | None:
    try:
        return datetime.fromtimestamp(float(value), tz=timezone.utc)
    except (TypeError, ValueError, OverflowError, OSError):
        return None


async def _store_messages(session: AsyncSession, conversation_id: str, messages: list) -> datetime | None:
    """Chat history, each line once however often the bot sends it. Returns the newest time."""
    newest = None
    for m in messages or []:
        if not isinstance(m, dict):
            continue
        text = _clip(m.get("text"), 4000)
        role = _clip(m.get("role"), 16) or "user"
        if not text:
            continue
        sent_at = _epoch(m.get("ts")) or utcnow()
        digest = hashlib.sha1(f"{role}|{m.get('ts')}|{text}".encode()).hexdigest()[:32]
        file_key = valid_key(m.get("file"))
        author = _clip(m.get("author"), 120)
        stmt = insert(BotMessage).values(conversation_id=conversation_id, role=role, text=text, sent_at=sent_at,
                                         digest=digest, file_key=file_key, author=author)
        extra = {k: v for k, v in (("file_key", file_key), ("author", author)) if v}
        if extra:  # the same line may have come earlier without them (in a full transcript)
            stmt = stmt.on_conflict_do_update(constraint="uq_bot_messages_digest", set_=extra)
        else:
            stmt = stmt.on_conflict_do_nothing(constraint="uq_bot_messages_digest")
        await session.execute(stmt)
        newest = max(newest, sent_at) if newest else sent_at
    return newest


async def _assign_from_bot(session: AsyncSession, lead: Lead, manager: Any) -> None:
    """A manager took the lead in the bot: it becomes theirs here too (matched by Telegram ID)."""
    user = await _user_by_tg(session, manager)
    if user is None or user.id == lead.responsible_id:
        return
    add_event(session, lead, "responsible_changed", None, from_user_id=lead.responsible_id, to_user_id=user.id, via=SOURCE)
    lead.responsible_id = user.id
    await notify(session, user_id=user.id, type="lead.assigned", title=f"Вам назначен лид: {lead.title}",
                 params={"name": lead.title}, entity_type="lead", entity_id=lead.id)


def _parse_time(value: Any) -> datetime | None:
    if not value:
        return None
    try:
        when = datetime.fromisoformat(str(value).strip().replace("Z", "+00:00"))
    except ValueError:
        return None
    return when if when.tzinfo else when.replace(tzinfo=timezone(timedelta(hours=5)))  # bot times are Dushanbe local


async def _bot_task(session: AsyncSession, lead: Lead, key: str, title: str, description: str | None,
                    due_at: datetime | None) -> Task | None:
    """One reminder per key per lead, however many times the bot repeats itself."""
    tasks = dict((lead.extra or {}).get("bot_tasks") or {})
    if key in tasks:
        return None
    task = Task(title=title[:300], description=description, due_at=due_at, responsible_id=lead.responsible_id,
                created_by_id=None, lead_id=lead.id)
    session.add(task)
    await session.flush()
    tasks[key] = task.id
    lead.extra = {**(lead.extra or {}), "bot_tasks": tasks}
    add_event(session, lead, "task_created", None, task_id=task.id, title=task.title,
              due_at=due_at.isoformat() if due_at else None, via=SOURCE)
    record(session, actor_id=None, action="task.create", entity=task, after=snapshot(task), meta={"source": SOURCE})
    await notify(session, user_id=lead.responsible_id, type="task.assigned", title=f"Новая задача: {task.title}",
                 params={"name": task.title}, entity_type="task", entity_id=task.id)
    return task


async def _close_bot_task(session: AsyncSession, lead: Lead, key: str) -> None:
    task_id = ((lead.extra or {}).get("bot_tasks") or {}).get(key)
    task = await session.get(Task, task_id) if task_id else None
    if task is not None and task.status == "open":
        task.status, task.completed_at = "done", utcnow()
        add_event(session, lead, "task_done", None, task_id=task.id, title=task.title, via=SOURCE)


async def _reminders(session: AsyncSession, lead: Lead, event: str, payload: dict) -> None:
    order = payload.get("order") or {}
    customer = payload.get("customer") or {}
    tier = order.get("tier") or "?"
    task = payload.get("task") or {}
    if task and event not in CALL_DONE_EVENTS:
        minutes = task.get("due_in_minutes")
        due = utcnow() + timedelta(minutes=int(minutes)) if isinstance(minutes, (int, float)) else None
        lines = [f"Cora AI · {tier}", customer.get("phone"), (payload.get("calendar") or {}).get("demo_text")]
        await _bot_task(session, lead, "call", f"Qo'ng'iroq qilish: {lead.title}",
                        "\n".join(str(x) for x in lines if x), due)
    cal = payload.get("calendar") or {}
    demo_at = _parse_time(cal.get("demo_iso"))
    if demo_at is not None and event not in CLOSED_EVENTS:
        await _bot_task(session, lead, f"demo:{demo_at.isoformat()}", f"Demo: {lead.title}",
                        _clip(cal.get("demo_text"), 300), demo_at)
    if event in CALL_DONE_EVENTS:
        await _close_bot_task(session, lead, "call")


def _notes(session: AsyncSession, lead: Lead, payload: dict) -> None:
    """What the bot wants the manager to know: questions to clarify at the demo and the customer's own words."""
    audit = payload.get("audit") or {}
    items = [("note", t) for t in audit.get("clarify_at_demo") or []] + [("message", t) for t in audit.get("quotes") or []]
    seen = list((lead.extra or {}).get("bot_notes") or [])
    for kind, text in items:
        text = _clip(text, 2000)
        if not text:
            continue
        digest = hashlib.sha1(f"{kind}:{text}".encode()).hexdigest()[:16]
        if digest in seen:
            continue
        seen.append(digest)
        add_event(session, lead, "note", None, text=text, kind=kind, via=SOURCE)
    if seen:
        lead.extra = {**(lead.extra or {}), "bot_notes": seen[-200:]}


async def _find_lead(session: AsyncSession, conversation_id: str, phone: str | None) -> Lead | None:
    lead = await session.scalar(
        select(Lead).where(Lead.external_source == SOURCE, Lead.external_id == conversation_id).with_for_update()
    )
    if lead is None and phone:
        # A lead someone already typed in by hand for the same phone gets linked, not duplicated.
        lead = await session.scalar(
            select(Lead)
            .where(Lead.phone == phone, Lead.external_id.is_(None), Lead.archived_at.is_(None), Lead.status == "open")
            .order_by(Lead.id.desc())
            .with_for_update()
        )
        if lead is not None:
            lead.external_source, lead.external_id = SOURCE, conversation_id
    return lead


async def handle_bot_event(session: AsyncSession, event: str, payload: dict) -> tuple[Lead | None, bool]:
    """Apply one bot event. Returns (lead, created)."""
    conversation_id = _clip(payload.get("conversation_id"), 64)
    if not conversation_id:
        return None, False
    customer = payload.get("customer") or {}
    phone = _clip(customer.get("phone"), 32)
    summary = _summary(payload)

    lead = await _find_lead(session, conversation_id, phone)
    created = False
    if lead is None:
        responsible_id = await _responsible(session)
        if responsible_id is None:
            return None, False
        pipeline = await default_pipeline(session)
        stage = await first_stage(session, pipeline.id)
        channel = (customer.get("channel") or "").lower()
        title = (
            _clip(customer.get("business_name"), 200)
            or _clip(customer.get("name"), 200)
            or phone
            or f"Cora bot #{conversation_id}"
        )
        lead = Lead(
            title=title,
            contact_name=_clip(customer.get("name"), 200),
            phone=phone,
            company=_clip(customer.get("business_name"), 200),
            source=channel if channel in CHANNEL_SOURCES else "telegram",
            region=_clip(customer.get("city"), 80),
            responsible_id=responsible_id,
            origin_tag=SOURCE,
            external_source=SOURCE,
            external_id=conversation_id,
            extra={"bot": summary},
        )
        apply_stage(lead, stage)
        lead.last_touch_at = utcnow()
        session.add(lead)
        await session.flush()
        created = True
        add_event(session, lead, "created", None, source=lead.source, stage_id=stage.id,
                  responsible_id=responsible_id, via="cora_bot")
        record(session, actor_id=None, action="lead.create", entity=lead, after=snapshot(lead),
               meta={"source": SOURCE, "event": event})
        await notify_many(
            session, await _recipients(session, responsible_id), type="lead.new", title=f"Новый лид из бота: {lead.title}",
            body=f"Cora bot · {summary.get('tier') or '?'}",
            params={"name": lead.title, "source": lead.source, "region": lead.region or ""},
            entity_type="lead", entity_id=lead.id,
        )
    else:
        # Fill what was missing; never overwrite what a person typed.
        for field, value in (
            ("contact_name", _clip(customer.get("name"), 200)),
            ("phone", phone),
            ("company", _clip(customer.get("business_name"), 200)),
            ("region", _clip(customer.get("city"), 80)),
        ):
            if value and not getattr(lead, field):
                setattr(lead, field, value)
        bot = dict((lead.extra or {}).get("bot") or {})
        bot.update({k: v for k, v in summary.items() if v not in (None, [], "")})
        lead.extra = {**(lead.extra or {}), "bot": bot}
        lead.last_touch_at = utcnow()

    add_event(session, lead, "bot", None, event=event, tier=summary.get("tier"), score=summary.get("score"),
              manager=summary.get("manager"), demo=summary.get("demo"))

    if event == "lead.claimed":
        await _assign_from_bot(session, lead, payload.get("manager"))
    _notes(session, lead, payload)
    await _reminders(session, lead, event, payload)

    if event == "lead.handoff" and not created:
        await notify_many(
            session, await _recipients(session, lead.responsible_id), type="bot.handoff",
            title=f"Клиент просит оператора: {lead.title}",
            params={"name": lead.title}, entity_type="lead", entity_id=lead.id,
        )
    if event in ("lead.won", "lead.lost", "lead.rejected"):
        stage = await first_stage(session, lead.pipeline_id, "won" if event == "lead.won" else "lost")
        if stage is not None:
            await change_stage(session, lead, stage, None)
    return lead, created


# ------------------------------------------------------------------ support tickets
TICKET_STATUS_BY_EVENT = {
    "lead.claimed": "in_progress",
    "lead.contacted": "resolved",
    "lead.done": "resolved",
    "lead.won": "resolved",
    "lead.rejected": "closed",
    "lead.lost": "closed",
}


async def handle_ticket(session: AsyncSession, event: str, payload: dict) -> tuple[SupportTicket | None, bool]:
    conversation_id = _clip(payload.get("conversation_id"), 64)
    if not conversation_id:
        return None, False
    customer = payload.get("customer") or {}
    phone = _clip(customer.get("phone"), 32)
    problem = _clip((payload.get("problem") or {}).get("text"), 4000)
    summary = _summary(payload)
    manager_user = await _user_by_tg(session, payload.get("manager"))
    ticket = await session.scalar(
        select(SupportTicket).where(SupportTicket.conversation_id == conversation_id).with_for_update()
    )
    created = False
    if ticket is None:
        responsible_id = manager_user.id if manager_user else await _responsible(session)
        customer_id = None
        if phone:
            customer_id = await session.scalar(
                select(Customer.id).where(Customer.phone == phone, Customer.archived_at.is_(None)).order_by(Customer.id.desc())
            )
        title = (
            _clip(customer.get("business_name"), 200) or _clip(customer.get("name"), 200) or phone or f"#{conversation_id}"
        )
        ticket = SupportTicket(
            conversation_id=conversation_id, title=title, contact_name=_clip(customer.get("name"), 200), phone=phone,
            channel=_clip(customer.get("channel"), 32), problem=problem, status="open", responsible_id=responsible_id,
            customer_id=customer_id, manager_name=_clip((payload.get("manager") or {}).get("name"), 200),
            conversation_url=_clip(payload.get("conversation_url"), 300), extra={"bot": summary},
        )
        session.add(ticket)
        await session.flush()
        created = True
        record(session, actor_id=None, action="support.create", entity=ticket, after=snapshot(ticket),
               meta={"source": SOURCE, "event": event})
        await notify_many(
            session, await _recipients(session, responsible_id), type="support.new", title=f"Muammo: {title}",
            body=(problem or "")[:300] or None, params={"name": title, "problem": (problem or "")[:200]},
            entity_type="support", entity_id=ticket.id,
        )
    else:
        if problem:
            ticket.problem = problem
        if phone and not ticket.phone:
            ticket.phone = phone
        bot = dict((ticket.extra or {}).get("bot") or {})
        bot.update({k: v for k, v in summary.items() if v not in (None, [], "")})
        ticket.extra = {**(ticket.extra or {}), "bot": bot}
        name = _clip((payload.get("manager") or {}).get("name"), 200)
        if name:
            ticket.manager_name = name

    if event == "lead.claimed" and manager_user is not None:
        ticket.responsible_id = manager_user.id
    new_status = TICKET_STATUS_BY_EVENT.get(event)
    if event == "lead.handoff" and not created and ticket.status in ("resolved", "closed"):
        new_status = "open"  # the customer came back with the problem: reopened
        await notify_many(
            session, await _recipients(session, ticket.responsible_id), type="support.reopened",
            title=f"Muammo qayta ochildi: {ticket.title}", params={"name": ticket.title},
            entity_type="support", entity_id=ticket.id,
        )
    if new_status and new_status != ticket.status:
        ticket.status = new_status
        ticket.resolved_at = utcnow() if new_status in ("resolved", "closed") else None
    await _store_messages(session, conversation_id, payload.get("transcript") or [])
    return ticket, created


# ------------------------------------------------------------------ chat lines and alerts
async def _targets(session: AsyncSession, conversation_id: str | None) -> tuple[Lead | None, SupportTicket | None]:
    if not conversation_id:
        return None, None
    lead = await session.scalar(select(Lead).where(Lead.external_source == SOURCE, Lead.external_id == conversation_id))
    ticket = await session.scalar(select(SupportTicket).where(SupportTicket.conversation_id == conversation_id))
    return lead, ticket


async def handle_message(session: AsyncSession, payload: dict) -> None:
    conversation_id = _clip(payload.get("conversation_id"), 64)
    if not conversation_id:
        return
    newest = await _store_messages(session, conversation_id, [payload.get("message") or {}])
    lead, ticket = await _targets(session, conversation_id)
    if newest and ticket is not None:
        ticket.last_message_at = newest
    if newest and lead is not None:
        lead.last_touch_at = newest


async def handle_notice(session: AsyncSession, payload: dict) -> None:
    text = _clip((payload.get("notice") or {}).get("text"), 1500)
    if not text:
        return
    lead, ticket = await _targets(session, _clip(payload.get("conversation_id"), 64))
    primary = (ticket.responsible_id if ticket else None) or (lead.responsible_id if lead else None) \
        or await _responsible(session)
    first, _, rest = text.partition("\n")
    entity = ("support", ticket.id) if ticket else ("lead", lead.id) if lead else (None, None)
    await notify_many(
        session, await _recipients(session, primary), type="bot.notice", title=first[:200],
        body=_clip(rest, 1000), entity_type=entity[0], entity_id=entity[1],
    )


async def _rated(session: AsyncSession, responsible_id: int | None, title: str, payload: dict,
                 entity_type: str, entity_id: int) -> None:
    """The customer rated the help they got (1-5 stars, maybe with a reason)."""
    svc = payload.get("service") or {}
    rating = svc.get("rating")
    if not rating:
        return
    stars = "⭐" * int(rating)
    reason = _clip(svc.get("reason"), 500)
    await notify_many(
        session, await _recipients(session, responsible_id), type="support.rated",
        title=f"{title}: {stars}", body=reason,
        params={"name": title, "stars": stars, "reason": reason or ""},
        entity_type=entity_type, entity_id=entity_id,
    )


async def receive(session: AsyncSession, event: str, payload: dict) -> dict:
    key = _clip(payload.get("idempotency_key"), 200) or f"{SOURCE}:{event}:{payload.get('conversation_id')}"
    seen = await session.scalar(select(IntegrationEvent).where(IntegrationEvent.idempotency_key == key))
    if seen is not None:
        return {"ok": True, "duplicate": True, "lead_id": seen.lead_id}
    result: dict = {"ok": True}
    lead = None
    if event == "lead.message":
        await handle_message(session, payload)
    elif event == "bot.notice":
        await handle_notice(session, payload)
    elif payload.get("kind") == "support":
        ticket, created = await handle_ticket(session, event, payload)
        result.update(ticket_id=ticket.id if ticket else None, created=created)
        if event == "lead.rated" and ticket is not None:
            await _rated(session, ticket.responsible_id, ticket.title, payload, "support", ticket.id)
    else:
        lead, created = await handle_bot_event(session, event, payload)
        if lead is not None:
            await _store_messages(session, lead.external_id, payload.get("transcript") or [])
            if event == "lead.rated":
                await _rated(session, lead.responsible_id, lead.title, payload, "lead", lead.id)
        result.update(lead_id=lead.id if lead else None, created=created)
    session.add(IntegrationEvent(source=SOURCE, idempotency_key=key, event=event, payload=payload,
                                 lead_id=lead.id if lead else None))
    await session.commit()
    return result
