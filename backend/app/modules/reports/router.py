"""Basic reports for F1 (M3 monthly billing, lead funnel). Full M10 comes in F7."""

from decimal import Decimal
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, Query
from sqlalchemy import and_, case, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.dates import add_months, month_bounds
from app.core.db import get_session, utcnow
from app.core.deps import Principal, require, scope_filter
from app.modules.auth.models import User
from app.modules.crm.models import Lead, LeadEvent, Pipeline, PipelineStage
from app.modules.customers.models import Customer, Payment, Subscription, Tariff
from app.modules.customers.schemas import CustomerOut
from app.modules.customers.service import expected_payment
from app.modules.integrations.models import BotMessage
from app.modules.support.models import SupportTicket

router = APIRouter(prefix="/reports", tags=["reports"])


def _by_currency(rows) -> dict[str, str]:
    return {cur: str(round(total or 0, 2)) for cur, total in rows if cur}


def _add(totals: dict, currency: str | None, amount) -> None:
    if currency and amount:
        totals[currency] = totals.get(currency, 0) + amount


def _fmt(totals: dict) -> dict[str, str]:
    return {cur: str(round(v, 2)) for cur, v in totals.items()}


async def _mrr(session: AsyncSession) -> dict[str, str]:
    """Monthly value of each active customer's latest paid period, per currency (what they actually pay).

    Bonus months spread the price: 1000 for 6 + 2 bonus months is 125 a month."""
    now = utcnow()
    latest = (
        select(Subscription.customer_id, Subscription.amount, Subscription.months + Subscription.bonus_months,
               Subscription.currency)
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
    bonus = (await session.execute(
        select(func.coalesce(func.sum(Payment.bonus_months), 0), func.count())
        .where(Payment.status == "confirmed", Payment.paid_at >= start, Payment.paid_at < end,
               Payment.bonus_months > 0)
    )).one()
    # Money out in the same month and what is left: revenue − expenses, per currency.
    from app.modules.expenses.models import Expense

    local_start, local_end = start.astimezone(tz).date(), (end.astimezone(tz).date())
    spent = dict((await session.execute(
        select(Expense.currency, func.sum(Expense.amount))
        .where(Expense.deleted_at.is_(None), Expense.spent_on >= local_start, Expense.spent_on < local_end)
        .group_by(Expense.currency)
    )).all())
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
        "revenue": (rev := _by_currency(revenue.all())),
        "profit": {c: f"{Decimal(rev.get(c, 0)) - Decimal(spent.get(c, 0)):.2f}" for c in sorted(set(rev) | set(spent))},
        "payments_count": payments_count or 0,
        "expenses": {c: f"{v:.2f}" for c, v in sorted(spent.items())},
        "bonus_months": int(bonus[0]),
        "bonus_payments": bonus[1],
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


# ------------------------------------------------------------------ analytics dashboard
PERIODS = {"7d": 7, "30d": 30, "90d": 90, "12m": 12}


def _range(period: str, tz: ZoneInfo) -> tuple[datetime, datetime, datetime, str, list[str]]:
    """[start, end) of the period, the start of the one before it, the bucket unit and the bucket labels."""
    local = utcnow().astimezone(tz)
    if period == "12m":
        end = add_months(datetime(local.year, local.month, 1, tzinfo=tz), 1)
        start = add_months(end, -12)
        prev = add_months(start, -12)
        labels = [add_months(start, i).strftime("%Y-%m") for i in range(12)]
        return start, end, prev, "month", labels
    days = PERIODS[period]
    today = datetime(local.year, local.month, local.day, tzinfo=tz)
    end = today + timedelta(days=1)
    start = end - timedelta(days=days)
    labels = [(start + timedelta(days=i)).strftime("%Y-%m-%d") for i in range(days)]
    return start, end, start - timedelta(days=days), "day", labels


@router.get("/analytics")
async def analytics(
    period: str = Query("30d", pattern="^(7d|30d|90d|12m)$"),
    _: Principal = Depends(require("reports.view")),
    session: AsyncSession = Depends(get_session),
) -> dict:
    """One dashboard over everything: money, sales, installations, support, the bot and the team."""
    tzname = get_settings().timezone
    tz = ZoneInfo(tzname)
    start, end, prev_start, unit, labels = _range(period, tz)
    fmt = "YYYY-MM" if unit == "month" else "YYYY-MM-DD"
    index = {k: i for i, k in enumerate(labels)}

    def bucket(col):
        return func.to_char(func.date_trunc(unit, func.timezone(tzname, col)), fmt)

    async def counts(col, *where) -> list[int]:
        out = [0] * len(labels)
        rows = await session.execute(
            select(bucket(col).label("b"), func.count()).where(col >= start, col < end, *where).group_by("b"))
        for b, n in rows.all():
            if b in index:
                out[index[b]] = n
        return out

    async def total(col, lo, hi, *where) -> int:
        return await session.scalar(select(func.count()).where(col >= lo, col < hi, *where)) or 0

    paid = func.coalesce(Payment.paid_at, Payment.created_at)

    async def revenue(lo, hi) -> dict[str, str]:
        rows = await session.execute(
            select(Payment.currency, func.sum(Payment.amount))
            .where(Payment.status == "confirmed", paid >= lo, paid < hi).group_by(Payment.currency))
        return _by_currency(rows.all())

    revenue_series: dict[str, list[float]] = {}
    for b, cur, amount in (await session.execute(
        select(bucket(paid).label("b"), Payment.currency, func.sum(Payment.amount))
        .where(Payment.status == "confirmed", paid >= start, paid < end).group_by("b", Payment.currency)
    )).all():
        if b in index:
            revenue_series.setdefault(cur, [0.0] * len(labels))[index[b]] = float(amount or 0)

    # leads: created in the period, and how many of them are won now (cohort conversion)
    live_lead = Lead.archived_at.is_(None)
    won_stage = select(PipelineStage.id).where(PipelineStage.kind == "won")
    won_event = and_(LeadEvent.type == "stage_changed",
                     LeadEvent.payload["to_stage_id"].as_integer().in_(won_stage))

    async def lead_kpis(lo, hi) -> dict:
        created = await total(Lead.created_at, lo, hi, live_lead)
        won_cohort = await total(Lead.created_at, lo, hi, live_lead, Lead.status == "won")
        won = await session.scalar(
            select(func.count(func.distinct(LeadEvent.lead_id))).where(LeadEvent.created_at >= lo, LeadEvent.created_at < hi, won_event)
        ) or 0
        return {"created": created, "won": won, "conversion": round(won_cohort / created, 4) if created else 0}

    async def ticket_kpis(lo, hi) -> dict:
        opened = await total(SupportTicket.created_at, lo, hi)
        resolved = await total(SupportTicket.resolved_at, lo, hi)
        hours = await session.scalar(
            select(func.avg(func.extract("epoch", SupportTicket.resolved_at - SupportTicket.created_at) / 3600))
            .where(SupportTicket.resolved_at >= lo, SupportTicket.resolved_at < hi))
        return {"opened": opened, "resolved": resolved, "avg_hours": round(float(hours), 1) if hours is not None else None}

    rating_col = SupportTicket.extra["bot"]["rating"].as_integer()
    lead_rating = Lead.extra["bot"]["rating"].as_integer()

    async def ratings(lo, hi) -> dict:
        dist = {str(i): 0 for i in range(1, 6)}
        for col, model in ((rating_col, SupportTicket), (lead_rating, Lead)):
            for r, n in (await session.execute(
                select(col, func.count()).where(col.is_not(None), model.updated_at >= lo, model.updated_at < hi).group_by(col)
            )).all():
                if r and 1 <= int(r) <= 5:
                    dist[str(int(r))] += n
        n = sum(dist.values())
        avg = round(sum(int(k) * v for k, v in dist.items()) / n, 2) if n else None
        return {"avg": avg, "count": n, "dist": dist}

    async def installs(lo, hi) -> int:
        col = func.coalesce(Customer.installed_at, Customer.created_at)
        return await session.scalar(select(func.count()).select_from(Customer).where(col >= lo, col < hi)) or 0

    staff_line = BotMessage.text.like("[manager]%")
    msg_kind = case((BotMessage.role == "user", "client"), (staff_line, "staff"), else_="bot")

    async def bot_kpis(lo, hi) -> dict:
        rows = (await session.execute(
            select(msg_kind.label("k"), func.count()).where(BotMessage.sent_at >= lo, BotMessage.sent_at < hi).group_by("k")
        )).all()
        chats = await session.scalar(
            select(func.count(func.distinct(BotMessage.conversation_id))).where(BotMessage.sent_at >= lo, BotMessage.sent_at < hi)) or 0
        media = await total(BotMessage.sent_at, lo, hi, BotMessage.file_key.is_not(None))
        by = dict(rows)
        return {"chats": chats, "messages": sum(by.values()), "client": by.get("client", 0), "bot": by.get("bot", 0),
                "staff": by.get("staff", 0), "media": media}

    message_series = {"client": [0] * len(labels), "bot": [0] * len(labels), "staff": [0] * len(labels)}
    for b, k, n in (await session.execute(
        select(bucket(BotMessage.sent_at).label("b"), msg_kind.label("k"), func.count())
        .where(BotMessage.sent_at >= start, BotMessage.sent_at < end).group_by("b", "k")
    )).all():
        if b in index:
            message_series[k][index[b]] = n

    # where leads come from and where they stand
    in_period = and_(live_lead, Lead.created_at >= start, Lead.created_at < end)
    pipeline = await session.scalar(select(Pipeline).order_by(Pipeline.is_default.desc(), Pipeline.position, Pipeline.id).limit(1))
    funnel = []
    if pipeline is not None:
        by_stage = dict((await session.execute(
            select(Lead.stage_id, func.count()).where(in_period, Lead.pipeline_id == pipeline.id).group_by(Lead.stage_id))).all())
        for st in await session.scalars(select(PipelineStage).where(PipelineStage.pipeline_id == pipeline.id).order_by(PipelineStage.position)):
            funnel.append({"name": st.name, "kind": st.kind, "count": by_stage.get(st.id, 0)})

    async def grouped(col) -> dict[str, int]:
        return {str(k or ""): v for k, v in (await session.execute(select(col, func.count()).where(in_period).group_by(col))).all()}

    # the team
    staff = {}
    users = (await session.scalars(select(User).where(User.is_active.is_(True)).order_by(User.full_name))).all()
    for uid, n, won in (await session.execute(
        select(Lead.responsible_id, func.count(), func.sum(case((Lead.status == "won", 1), else_=0)))
        .where(in_period).group_by(Lead.responsible_id))).all():
        staff.setdefault(uid, {})["leads"], staff[uid]["won"] = n, int(won or 0)
    for uid, n in (await session.execute(
        select(SupportTicket.responsible_id, func.count())
        .where(SupportTicket.created_at >= start, SupportTicket.created_at < end).group_by(SupportTicket.responsible_id))).all():
        staff.setdefault(uid, {})["tickets"] = n
    for uid, n, avg_r in (await session.execute(
        select(SupportTicket.responsible_id, func.count(), func.avg(rating_col))
        .where(SupportTicket.resolved_at >= start, SupportTicket.resolved_at < end).group_by(SupportTicket.responsible_id))).all():
        staff.setdefault(uid, {})["resolved"] = n
        if avg_r is not None:
            staff[uid]["rating"] = round(float(avg_r), 2)
    for uid, n in (await session.execute(
        select(Payment.created_by_id, func.count())
        .where(Payment.status == "confirmed", paid >= start, paid < end).group_by(Payment.created_by_id))).all():
        staff.setdefault(uid, {})["payments"] = n
    team = [
        {"user_id": u.id, "name": u.full_name, "leads": 0, "won": 0, "tickets": 0, "resolved": 0, "payments": 0, "rating": None,
         **staff.get(u.id, {})}
        for u in users if u.id in staff
    ]
    team.sort(key=lambda r: (r["won"] + r["resolved"] + r["payments"], r["leads"] + r["tickets"]), reverse=True)

    by_status = dict((await session.execute(
        select(Customer.subscription_status, func.count()).where(Customer.archived_at.is_(None)).group_by(Customer.subscription_status))).all())

    return {
        "period": period, "unit": unit, "labels": labels,
        "from": start.isoformat(), "to": end.isoformat(),
        "kpis": {
            "revenue": await revenue(start, end), "revenue_prev": await revenue(prev_start, start),
            "leads": await lead_kpis(start, end), "leads_prev": await lead_kpis(prev_start, start),
            "installations": await installs(start, end), "installations_prev": await installs(prev_start, start),
            "tickets": await ticket_kpis(start, end), "tickets_prev": await ticket_kpis(prev_start, start),
            "rating": await ratings(start, end), "rating_prev": await ratings(prev_start, start),
            "bot": await bot_kpis(start, end), "bot_prev": await bot_kpis(prev_start, start),
            "mrr": await _mrr(session),
        },
        "series": {
            "revenue": revenue_series,
            "leads_created": await counts(Lead.created_at, live_lead),
            "leads_won": await counts(LeadEvent.created_at, won_event),
            "tickets_opened": await counts(SupportTicket.created_at),
            "tickets_resolved": await counts(SupportTicket.resolved_at),
            "messages": message_series,
        },
        "funnel": funnel,
        "sources": await grouped(Lead.source),
        "regions": await grouped(Lead.region),
        "installations_by_status": by_status,
        "team": team,
    }
