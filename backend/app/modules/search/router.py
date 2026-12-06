from fastapi import APIRouter, Depends, Query
from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db import get_session
from app.core.deps import Principal, get_principal, scope_filter
from app.core.query import like
from app.modules.auth.models import User
from app.modules.crm.models import Lead
from app.modules.customers.models import Customer
from app.modules.support.models import SupportTicket

router = APIRouter(prefix="/search", tags=["search"])


@router.get("")
async def global_search(
    q: str = Query(min_length=2, max_length=100),
    limit: int = Query(8, ge=1, le=25),
    principal: Principal = Depends(get_principal),
    session: AsyncSession = Depends(get_session),
) -> dict:
    """Cmd/Ctrl+K: leads, customers, users. Only what the caller may see.

    Trigram (pg_trgm) GIN indexes keep ILIKE fast at the TZ's 100 000 rows.
    """
    pattern = like(q.strip())
    digits = "".join(ch for ch in q if ch.isdigit())
    result: dict[str, list] = {"leads": [], "customers": [], "tickets": [], "users": []}

    if principal.has("leads.view"):
        conds = [Lead.title.ilike(pattern), Lead.contact_name.ilike(pattern), Lead.company.ilike(pattern)]
        if len(digits) >= 3:
            conds.append(Lead.phone.ilike(like(digits)))
        rows = await session.execute(
            select(Lead.id, Lead.title, Lead.phone, Lead.status)
            .where(or_(*conds), Lead.archived_at.is_(None),
                   scope_filter(principal, "leads.view", Lead.responsible_id, Lead.region))
            .order_by(Lead.updated_at.desc())
            .limit(limit)
        )
        result["leads"] = [{"id": r.id, "title": r.title, "phone": r.phone, "status": r.status} for r in rows]

    if principal.has("customers.view"):
        conds = [Customer.business_name.ilike(pattern), Customer.owner_name.ilike(pattern)]
        if len(digits) >= 3:
            conds.append(Customer.phone.ilike(like(digits)))
        rows = await session.execute(
            select(Customer.id, Customer.business_name, Customer.phone, Customer.subscription_status)
            .where(or_(*conds), Customer.archived_at.is_(None),
                   scope_filter(principal, "customers.view", Customer.attached_user_id, Customer.region))
            .order_by(Customer.updated_at.desc())
            .limit(limit)
        )
        result["customers"] = [
            {"id": r.id, "title": r.business_name, "phone": r.phone, "status": r.subscription_status} for r in rows
        ]

    if principal.has("support.view"):
        conds = [SupportTicket.title.ilike(pattern), SupportTicket.contact_name.ilike(pattern),
                 SupportTicket.problem.ilike(pattern)]
        if len(digits) >= 3:
            conds.append(SupportTicket.phone.ilike(like(digits)))
        rows = await session.execute(
            select(SupportTicket.id, SupportTicket.title, SupportTicket.contact_name, SupportTicket.phone, SupportTicket.status)
            .where(or_(*conds), scope_filter(principal, "support.view", SupportTicket.responsible_id))
            .order_by(SupportTicket.id.desc())
            .limit(limit)
        )
        result["tickets"] = [
            {"id": r.id, "title": r.contact_name or r.title, "phone": r.phone, "status": r.status} for r in rows
        ]

    if principal.has("users.view"):
        rows = await session.execute(
            select(User.id, User.full_name, User.phone)
            .where(or_(User.full_name.ilike(pattern), func.coalesce(User.email, "").ilike(pattern)))
            .limit(limit)
        )
        result["users"] = [{"id": r.id, "title": r.full_name, "phone": r.phone} for r in rows]

    return result
