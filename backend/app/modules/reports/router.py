"""Basic reports for F1 (M3 monthly billing, lead funnel). Full M10 comes in F7."""

from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, Query
from sqlalchemy import and_, case, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.dates import month_bounds
from app.core.db import get_session, utcnow
from app.core.deps import Principal, require, scope_filter
from app.modules.crm.models import Lead
from app.modules.customers.models import Customer, Payment, Subscription, Tariff
from app.modules.customers.schemas import CustomerOut
from app.modules.customers.service import expected_payment

router = APIRouter(prefix="/reports", tags=["reports"])


def _by_currency(rows) -> dict[str, str]:
    return {cur: str(round(total or 0, 2)) for cur, total in rows if cur}


def _add(totals: dict, currency: str | None, amount) -> None:
    if currency and amount:
        totals[currency] = totals.get(currency, 0) + amount


def _fmt(totals: dict) -> dict[str, str]:
    return {cur: str(round(v, 2)) for cur, v in totals.items()}


async def _mrr(session: AsyncSession) -> dict[str, str]:
    """Monthly value of each active customer's latest paid period, per currency (what they actually pay)."""
    now = utcnow()
    latest = (
        select(Subscription.customer_id, Subscription.amount, Subscription.months, Subscription.currency)
        .join(Customer, Customer.id == Subscription.customer_id)
        .where(
            Customer.archived_at.is_(None), Customer.subscription_status == "active",
            Subscription.is_trial.is_(False), Subscription.months > 0, Subscription.ends_at > now,
        )
        .order_by(Subscription.customer_id, Subscription.ends_at.desc())
        .distinct(Subscription.customer_id)
    )
    totals: dict = {}
    for _, amount, months, currency in (await session.execute(latest)).all():
        _add(totals, currency, amount / months)
    return _fmt(totals)


async def _expected(session: AsyncSession, *conditions) -> dict[str, str]:
    totals: dict = {}
    rows = await session.execute(
        select(Customer, Tariff).outerjoin(Tariff, Tariff.id == Customer.tariff_id).where(*conditions)
    )
    for customer, tariff in rows.all():
        amount, currency = expected_payment(customer, tariff)
        _add(totals, currency, amount)
    return _fmt(totals)


@router.get("/subscriptions")
async def subscriptions_report(
    month: str | None = Query(None, pattern=r"^\d{4}-(0[1-9]|1[0-2])$", description="YYYY-MM, default: joriy oy"),
    _: Principal = Depends(require("reports.view")),
    session: AsyncSession = Depends(get_session),
) -> dict:
    tz = ZoneInfo(get_settings().timezone)
    if month:
        year, mon = map(int, month.split("-"))
    else:
        now_local = utcnow().astimezone(tz)
        year, mon = now_local.year, now_local.month
    start, end = month_bounds(year, mon, tz)
    live = Customer.archived_at.is_(None)

    revenue = await session.execute(
        select(Payment.currency, func.sum(Payment.amount))
        .where(Payment.status == "confirmed", Payment.paid_at >= start, Payment.paid_at < end)
        .group_by(Payment.currency)
    )
    payments_count = await session.scalar(
        select(func.count()).select_from(Payment)
        .where(Payment.status == "confirmed", Payment.paid_at >= start, Payment.paid_at < end)
    )
    mrr = await _mrr(session)
    expected = await _expected(
        session, live, Customer.subscription_status.in_(("trial", "active", "overdue")),
        Customer.next_payment_at >= start, Customer.next_payment_at < end,
    )
    overdue_amount = await _expected(session, live, Customer.subscription_status == "overdue")
    by_status = dict(
        (await session.execute(
            select(Customer.subscription_status, func.count()).where(live).group_by(Customer.subscription_status)
        )).all()
    )
    new_customers = await session.scalar(
        select(func.count()).select_from(Customer).where(Customer.created_at >= start, Customer.created_at < end)
    )
    churned = await session.scalar(
        select(func.count()).select_from(Customer).where(Customer.blocked_at >= start, Customer.blocked_at < end)
    )
    return {
        "month": f"{year:04d}-{mon:02d}",
        "revenue": _by_currency(revenue.all()),
        "payments_count": payments_count or 0,
        "mrr": mrr,
        "expected_payments": expected,
        "overdue_amount": overdue_amount,
        "customers_by_status": by_status,
        "new_customers": new_customers or 0,
        "churned_customers": churned or 0,
    }


@router.get("/leads")
async def leads_report(
    date_from: datetime | None = None,
    date_to: datetime | None = None,
    _: Principal = Depends(require("reports.view")),
    session: AsyncSession = Depends(get_session),
) -> dict:
    conds = [Lead.archived_at.is_(None)]
    if date_from:
        conds.append(Lead.created_at >= date_from)
    if date_to:
        conds.append(Lead.created_at < date_to)
    where = and_(*conds)

    async def grouped(col):
        rows = await session.execute(select(col, func.count()).where(where).group_by(col))
        return {str(k) if k is not None else "": v for k, v in rows.all()}

    total = await session.scalar(select(func.count()).select_from(Lead).where(where)) or 0
    by_status = await grouped(Lead.status)
    by_responsible = await session.execute(
        select(
            Lead.responsible_id,
            func.count(),
            func.sum(case((Lead.status == "won", 1), else_=0)),
        ).where(where).group_by(Lead.responsible_id)
    )
    return {
        "total": total,
        "by_status": by_status,
        "by_source": await grouped(Lead.source),
        "by_region": await grouped(Lead.region),
        "conversion_rate": round(by_status.get("won", 0) / total, 4) if total else 0,
        "by_responsible": [
            {"user_id": uid, "total": cnt, "won": int(won or 0)} for uid, cnt, won in by_responsible.all()
        ],
    }


@router.get("/dashboard")
async def dashboard(
    principal: Principal = Depends(require("customers.view")),
    session: AsyncSession = Depends(get_session),
) -> dict:
    """Home page: subscription control at a glance, limited to the caller's scope."""
    tz = ZoneInfo(get_settings().timezone)
    now = utcnow()
    local = now.astimezone(tz)
    start, end = month_bounds(local.year, local.month, tz)
    base = and_(
        Customer.archived_at.is_(None),
        scope_filter(principal, "customers.view", Customer.attached_user_id, Customer.region),
    )

    by_status = dict(
        (await session.execute(
            select(Customer.subscription_status, func.count()).where(base).group_by(Customer.subscription_status)
        )).all()
    )

    async def pick(*conds, order=Customer.next_payment_at.asc(), limit=10):
        rows = (await session.scalars(select(Customer).where(base, *conds).order_by(order).limit(limit))).all()
        total = await session.scalar(select(func.count()).select_from(Customer).where(base, *conds))
        return {"total": total or 0, "items": [CustomerOut.model_validate(r) for r in rows]}

    trial_ending = await pick(
        Customer.subscription_status == "trial", Customer.next_payment_at < now + timedelta(days=3)
    )
    expiring = await pick(
        Customer.subscription_status == "active", Customer.next_payment_at < now + timedelta(days=7)
    )
    overdue = await pick(Customer.subscription_status == "overdue")
    installed_month = await session.scalar(
        select(func.count()).select_from(Customer).where(base, Customer.installed_at >= start, Customer.installed_at < end)
    )
    result = {
        "by_status": by_status,
        "total": sum(by_status.values()),
        "installed_this_month": installed_month or 0,
        "trial_ending": trial_ending,
        "expiring": expiring,
        "overdue": overdue,
    }
    if principal.has("payments.view"):
        revenue = await session.execute(
            select(Payment.currency, func.sum(Payment.amount))
            .where(Payment.status == "confirmed", Payment.paid_at >= start, Payment.paid_at < end)
            .group_by(Payment.currency)
        )
        result["revenue_this_month"] = _by_currency(revenue.all())
        result["pending_payments"] = await session.scalar(
            select(func.count()).select_from(Payment).where(Payment.status == "pending")
        ) or 0
    if principal.has("reports.view"):
        result["mrr"] = await _mrr(session)
    return result
