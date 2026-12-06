from datetime import datetime, timedelta

from fastapi import APIRouter, Depends, Query
from sqlalchemy import String, cast, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db import get_session, utcnow
from app.core.deps import Principal, require
from app.core.query import like
from app.core.schemas import ORMModel, Page, Pagination
from app.modules.audit.models import AuditLog

router = APIRouter(prefix="/audit", tags=["audit"])

# action prefix -> section shown in the journal
CATEGORIES: dict[str, tuple[str, ...]] = {
    "security": ("auth", "security", "access"),
    "leads": ("lead", "stage", "pipeline"),
    "customers": ("customer",),
    "payments": ("payment",),
    "tasks": ("task",),
    "support": ("support", "chat"),
    "team": ("user", "role", "team"),
    "settings": ("setting", "tariff", "integration"),
    "export": ("export",),
}
# what an owner wants to see first: money, access, people, the system
SENSITIVE = ("payment.confirm", "payment.cancel", "role.", "user.roles", "user.password_reset", "user.create",
             "setting.", "integration.", "security.", "auth.password", "auth.2fa", "auth.reset", "export.",
             "access.denied", "customer.archive", "lead.delete", "lead.archive", "lead.bulk.")


class AuditOut(ORMModel):
    id: int
    actor_id: int | None
    action: str
    entity_type: str | None
    entity_id: str | None
    entity_name: str | None = None
    before: dict | None
    after: dict | None
    meta: dict
    created_at: datetime


def _filtered(stmt, *, entity_type=None, entity_id=None, actor_id=None, action=None, category=None,
              sensitive=False, q=None, date_from=None, date_to=None, hide_logins=False):
    if entity_type:
        stmt = stmt.where(AuditLog.entity_type == entity_type)
    if entity_id:
        stmt = stmt.where(AuditLog.entity_id == entity_id)
    if actor_id:
        stmt = stmt.where(AuditLog.actor_id == actor_id)
    if action:
        stmt = stmt.where(AuditLog.action == action)
    if category in CATEGORIES:
        stmt = stmt.where(or_(*[AuditLog.action.like(f"{p}.%") for p in CATEGORIES[category]]))
    if sensitive:
        stmt = stmt.where(or_(*[AuditLog.action.like(f"{p}%" if p.endswith(".") else p) for p in SENSITIVE]))
    if hide_logins:
        stmt = stmt.where(AuditLog.action != "auth.login")
    if q and q.strip():
        pat = like(q.strip())
        stmt = stmt.where(or_(AuditLog.action.ilike(pat), AuditLog.entity_id.ilike(pat),
                              cast(AuditLog.meta, String).ilike(pat), cast(AuditLog.after, String).ilike(pat),
                              cast(AuditLog.before, String).ilike(pat)))
    if date_from:
        stmt = stmt.where(AuditLog.created_at >= date_from)
    if date_to:
        stmt = stmt.where(AuditLog.created_at < date_to)
    return stmt


async def _names(session: AsyncSession, rows: list[AuditLog]) -> dict[tuple[str, str], str]:
    """Human names for the objects on this page (one query per kind)."""
    from app.modules.auth.models import Role, User
    from app.modules.crm.models import Lead, Task
    from app.modules.customers.models import Customer, Tariff
    from app.modules.support.models import SupportTicket

    cols = {"customers": (Customer, Customer.business_name), "leads": (Lead, Lead.title), "tasks": (Task, Task.title),
            "users": (User, User.full_name), "roles": (Role, Role.name), "tariffs": (Tariff, Tariff.name),
            "support_tickets": (SupportTicket, SupportTicket.title)}
    want: dict[str, set[int]] = {}
    for r in rows:
        if r.entity_type in cols and r.entity_id and r.entity_id.isdigit():
            want.setdefault(r.entity_type, set()).add(int(r.entity_id))
    out: dict[tuple[str, str], str] = {}
    for kind, ids in want.items():
        model, col = cols[kind]
        for i, name in (await session.execute(select(model.id, col).where(model.id.in_(ids)))).all():
            out[(kind, str(i))] = name
    # payments: say whose payment it was
    pids = {int(r.entity_id) for r in rows if r.entity_type == "payments" and r.entity_id and r.entity_id.isdigit()}
    if pids:
        from app.modules.customers.models import Payment

        for i, amount, cur, name in (await session.execute(
                select(Payment.id, Payment.amount, Payment.currency, Customer.business_name)
                .join(Customer, Customer.id == Payment.customer_id).where(Payment.id.in_(pids)))).all():
            out[("payments", str(i))] = f"{name} · {amount:g} {cur}"
    return out


@router.get("", response_model=Page[AuditOut])
async def list_audit(
    entity_type: str | None = None,
    entity_id: str | None = None,
    actor_id: int | None = None,
    action: str | None = None,
    category: str | None = None,
    sensitive: bool = False,
    hide_logins: bool = False,
    q: str | None = Query(default=None, max_length=100),
    date_from: datetime | None = None,
    date_to: datetime | None = None,
    page: Pagination = Depends(),
    _: Principal = Depends(require("audit.view")),
    session: AsyncSession = Depends(get_session),
):
    stmt = _filtered(select(AuditLog), entity_type=entity_type, entity_id=entity_id, actor_id=actor_id, action=action,
                     category=category, sensitive=sensitive, q=q, date_from=date_from, date_to=date_to,
                     hide_logins=hide_logins)
    total = await session.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    rows = (await session.scalars(stmt.order_by(AuditLog.id.desc()).limit(page.limit).offset(page.offset))).all()
    names = await _names(session, list(rows))
    items = []
    for r in rows:
        item = AuditOut.model_validate(r)
        item.entity_name = names.get((r.entity_type or "", r.entity_id or ""))
        items.append(item)
    return {"items": items, "total": total, "limit": page.limit, "offset": page.offset}


@router.get("/summary")
async def audit_summary(
    actor_id: int | None = None,
    date_from: datetime | None = None,
    date_to: datetime | None = None,
    _: Principal = Depends(require("audit.view")),
    session: AsyncSession = Depends(get_session),
) -> dict:
    """Totals for the journal header: counts, sections, the busiest people and a day-by-day line."""
    now = utcnow()
    start = date_from or now - timedelta(days=30)
    base = _filtered(select(AuditLog), actor_id=actor_id, date_from=start, date_to=date_to)
    sub = base.subquery()
    total = await session.scalar(select(func.count()).select_from(sub)) or 0
    people = await session.scalar(select(func.count(func.distinct(sub.c.actor_id)))) or 0
    sensitive = await session.scalar(select(func.count()).select_from(
        _filtered(select(AuditLog), actor_id=actor_id, date_from=start, date_to=date_to, sensitive=True).subquery())) or 0
    today_start = now.replace(hour=0, minute=0, second=0, microsecond=0)
    today = await session.scalar(select(func.count()).select_from(
        _filtered(select(AuditLog), actor_id=actor_id, date_from=today_start).subquery())) or 0
    prefix = func.split_part(sub.c.action, ".", 1)
    by_prefix = dict((await session.execute(select(prefix, func.count()).group_by(prefix))).all())
    categories = {c: sum(by_prefix.get(p, 0) for p in ps) for c, ps in CATEGORIES.items()}
    day = func.date_trunc("day", sub.c.created_at)
    days = [{"day": d.date().isoformat(), "count": n}
            for d, n in (await session.execute(select(day, func.count()).group_by(day).order_by(day))).all()]
    top = [{"actor_id": a, "count": n} for a, n in (await session.execute(
        select(sub.c.actor_id, func.count()).where(sub.c.actor_id.is_not(None))
        .group_by(sub.c.actor_id).order_by(func.count().desc()).limit(5))).all()]
    return {"total": total, "today": today, "people": people, "sensitive": sensitive, "categories": categories,
            "days": days, "top": top, "since": start}
