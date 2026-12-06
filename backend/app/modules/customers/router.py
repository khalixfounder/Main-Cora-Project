import csv
import io
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, Query
from fastapi.responses import StreamingResponse
from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.db import get_session, utcnow
from app.core.deps import Principal, require, scope_filter
from app.core.errors import BusinessRuleError, NotFound, PermissionDenied
from app.core.query import like, paginate
from app.core.schemas import Page, Pagination
from app.modules.audit.service import record, snapshot
from app.modules.customers import schemas as s
from app.modules.customers import service
from app.modules.customers.models import Customer, Payment, Subscription, Tariff
from app.modules.settings.service import get_value

customers_router = APIRouter(prefix="/customers", tags=["customers"])
payments_router = APIRouter(prefix="/payments", tags=["payments"])
tariffs_router = APIRouter(prefix="/tariffs", tags=["tariffs"])


# ------------------------------------------------------------------ tariffs


@tariffs_router.get("", response_model=list[s.TariffOut])
async def list_tariffs(
    include_inactive: bool = False,
    _: Principal = Depends(require("customers.view")),
    session: AsyncSession = Depends(get_session),
):
    stmt = select(Tariff).order_by(Tariff.position, Tariff.months, Tariff.id)
    if not include_inactive:
        stmt = stmt.where(Tariff.is_active)
    return (await session.scalars(stmt)).all()


@tariffs_router.post("", response_model=s.TariffOut, status_code=201)
async def create_tariff(
    data: s.TariffIn,
    principal: Principal = Depends(require("tariffs.manage")),
    session: AsyncSession = Depends(get_session),
):
    tariff = Tariff(**{**data.model_dump(), "prices": service.prices_json(data.prices)})
    session.add(tariff)
    await session.flush()
    record(session, actor_id=principal.id, action="tariff.create", entity=tariff, after=snapshot(tariff))
    await session.commit()
    return tariff


@tariffs_router.patch("/{tariff_id}", response_model=s.TariffOut)
async def update_tariff(
    tariff_id: int,
    data: s.TariffUpdate,
    principal: Principal = Depends(require("tariffs.manage")),
    session: AsyncSession = Depends(get_session),
):
    tariff = await service.get_tariff(session, tariff_id)
    before = snapshot(tariff)
    for key, value in data.model_dump(exclude_unset=True).items():
        setattr(tariff, key, service.prices_json(value) if key == "prices" else value)
    record(session, actor_id=principal.id, action="tariff.update", entity=tariff, before=before, after=snapshot(tariff))
    await session.commit()
    return tariff


# ---------------------------------------------------------------- customers


def _customer_filters(stmt, *, status, subscription_status, region, product, attached_user_id, q, archived,
                      due_from=None, due_to=None, installed_from=None, installed_to=None):
    if due_from:
        stmt = stmt.where(Customer.next_payment_at >= due_from)
    if due_to:
        stmt = stmt.where(Customer.next_payment_at < due_to)
    if installed_from:
        stmt = stmt.where(Customer.installed_at >= installed_from)
    if installed_to:
        stmt = stmt.where(Customer.installed_at < installed_to)
    if status:
        stmt = stmt.where(Customer.status == status)
    if subscription_status:
        stmt = stmt.where(Customer.subscription_status == subscription_status)
    if region:
        stmt = stmt.where(Customer.region == region)
    if product:
        stmt = stmt.where(Customer.product == product)
    if attached_user_id:
        stmt = stmt.where(Customer.attached_user_id == attached_user_id)
    if q:
        pattern = like(q)
        stmt = stmt.where(
            or_(
                Customer.business_name.ilike(pattern),
                Customer.owner_name.ilike(pattern),
                Customer.phone.ilike(pattern),
            )
        )
    stmt = stmt.where(Customer.archived_at.is_not(None) if archived else Customer.archived_at.is_(None))
    return stmt


SORTS = {
    "created_desc": Customer.id.desc(),
    "name": Customer.business_name.asc(),
    "next_payment": Customer.next_payment_at.asc().nulls_last(),
}


@customers_router.get("", response_model=Page[s.CustomerOut])
async def list_customers(
    status: s.CustomerStatus | None = None,
    subscription_status: s.SubscriptionStatus | None = None,
    region: str | None = None,
    product: str | None = None,
    attached_user_id: int | None = None,
    q: str | None = None,
    archived: bool = False,
    due_from: datetime | None = None,
    due_to: datetime | None = None,
    installed_from: datetime | None = None,
    installed_to: datetime | None = None,
    sort: str = Query("created_desc", pattern="^(created_desc|name|next_payment)$"),
    page: Pagination = Depends(),
    principal: Principal = Depends(require("customers.view")),
    session: AsyncSession = Depends(get_session),
):
    stmt = select(Customer).where(
        scope_filter(principal, "customers.view", Customer.attached_user_id, Customer.region)
    )
    stmt = _customer_filters(
        stmt, status=status, subscription_status=subscription_status, region=region, product=product,
        attached_user_id=attached_user_id, q=q, archived=archived, due_from=due_from, due_to=due_to,
        installed_from=installed_from, installed_to=installed_to,
    ).order_by(SORTS[sort], Customer.id.desc())
    return await paginate(session, stmt, page, s.CustomerOut)


async def _debtors(session, principal, region, attached_user_id, product, min_days):
    now = utcnow()
    stmt = (
        select(Customer, Tariff)
        .outerjoin(Tariff, Tariff.id == Customer.tariff_id)
        .where(
            scope_filter(principal, "customers.view", Customer.attached_user_id, Customer.region),
            Customer.archived_at.is_(None),
            Customer.subscription_status == "overdue",
        )
        .order_by(Customer.next_payment_at.asc())
    )
    if region:
        stmt = stmt.where(Customer.region == region)
    if attached_user_id:
        stmt = stmt.where(Customer.attached_user_id == attached_user_id)
    if product:
        stmt = stmt.where(Customer.product == product)
    result = []
    for customer, tariff in (await session.execute(stmt)).all():
        days = (now - customer.next_payment_at).days if customer.next_payment_at else 0
        if min_days and days < min_days:
            continue
        amount, currency = service.expected_payment(customer, tariff)
        result.append(
            s.DebtorOut(
                customer=s.CustomerOut.model_validate(customer),
                days_overdue=days,
                expected_amount=amount,
                currency=currency,
            )
        )
    return result


@customers_router.get("/debtors", response_model=list[s.DebtorOut])
async def list_debtors(
    region: str | None = None,
    attached_user_id: int | None = None,
    product: str | None = None,
    min_days: int = Query(0, ge=0),
    principal: Principal = Depends(require("customers.view")),
    session: AsyncSession = Depends(get_session),
):
    return await _debtors(session, principal, region, attached_user_id, product, min_days)


DEBTOR_HEADERS = {
    "uz": ["id", "biznes", "egasi", "telefon", "viloyat", "mahsulot", "to'lov sanasi", "kechikish (kun)", "summa", "valyuta"],
    "tg": ["id", "тиҷорат", "соҳиб", "телефон", "минтақа", "маҳсулот", "санаи пардохт", "таъхир (рӯз)", "маблағ", "асъор"],
    "ru": ["id", "бизнес", "владелец", "телефон", "регион", "продукт", "дата оплаты", "просрочка (дн.)", "сумма", "валюта"],
    "en": ["id", "business", "owner", "phone", "region", "product", "due date", "days overdue", "amount", "currency"],
}


@customers_router.get("/debtors/export.csv")
async def export_debtors(
    region: str | None = None,
    attached_user_id: int | None = None,
    product: str | None = None,
    min_days: int = Query(0, ge=0),
    lang: str = "ru",
    principal: Principal = Depends(require("export.data")),
    session: AsyncSession = Depends(get_session),
):
    if not principal.has("customers.view"):
        raise PermissionDenied(details={"permission": "customers.view"})
    rows = await _debtors(session, principal, region, attached_user_id, product, min_days)
    buf = io.StringIO()
    buf.write("﻿")  # Excel opens UTF-8 correctly with a BOM
    w = csv.writer(buf)
    w.writerow(DEBTOR_HEADERS.get(lang, DEBTOR_HEADERS["ru"]))
    for d in rows:
        c = d.customer
        w.writerow([
            c.id, c.business_name, c.owner_name or "", c.phone or "", c.region or "", c.product or "",
            c.next_payment_at.date().isoformat() if c.next_payment_at else "",
            d.days_overdue, d.expected_amount if d.expected_amount is not None else "", d.currency or "",
        ])
    record(session, actor_id=principal.id, action="export.debtors", meta={"rows": len(rows)})
    await session.commit()
    return StreamingResponse(
        iter([buf.getvalue()]),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="debtors.csv"'},
    )


@customers_router.post("/jobs/billing")
async def run_billing_now(
    principal: Principal = Depends(require("settings.manage")),
    session: AsyncSession = Depends(get_session),
) -> dict:
    """Run the overdue / reminder job now (it also runs every minute)."""
    result = await service.run_billing_jobs(session)
    await session.commit()
    return result


@customers_router.post("", response_model=s.CustomerOut, status_code=201)
async def create_customer(
    data: s.CustomerCreate,
    principal: Principal = Depends(require("customers.create")),
    session: AsyncSession = Depends(get_session),
):
    customer = await service.create_customer(session, principal, data.model_dump())
    await session.commit()
    return customer


@customers_router.get("/{customer_id}", response_model=s.CustomerOut)
async def get_customer(
    customer_id: int,
    principal: Principal = Depends(require("customers.view")),
    session: AsyncSession = Depends(get_session),
):
    return await service.get_customer_scoped(session, principal, customer_id, "customers.view")


@customers_router.patch("/{customer_id}", response_model=s.CustomerOut)
async def update_customer(
    customer_id: int,
    data: s.CustomerUpdate,
    principal: Principal = Depends(require("customers.edit")),
    session: AsyncSession = Depends(get_session),
):
    customer = await service.get_customer_scoped(session, principal, customer_id, "customers.edit", lock=True)
    changes = data.model_dump(exclude_unset=True)
    if "tariff_id" in changes:
        await service.get_tariff(session, changes["tariff_id"])
    if "attached_user_id" in changes:
        if changes["attached_user_id"] is None:
            raise BusinessRuleError("Customer must stay attached to someone", code="attached_required")
        await service.ensure_user(session, changes["attached_user_id"])
    if "extra" in changes and changes["extra"] is None:
        changes["extra"] = {}
    before = snapshot(customer)
    for key, value in changes.items():
        setattr(customer, key, value)
    service.apply_status_side_effects(customer, utcnow())
    record(session, actor_id=principal.id, action="customer.update", entity=customer, before=before, after=snapshot(customer))
    await session.commit()
    return customer


async def _set_archived(session, principal, customer_id: int, archived: bool) -> Customer:
    customer = await service.get_customer_scoped(session, principal, customer_id, "customers.archive", lock=True)
    before = snapshot(customer)
    customer.archived_at = utcnow() if archived else None
    record(
        session, actor_id=principal.id, action="customer.archive" if archived else "customer.unarchive",
        entity=customer, before=before, after=snapshot(customer),
    )
    await session.commit()
    return customer


@customers_router.post("/{customer_id}/block", response_model=s.CustomerOut)
async def block_customer(
    customer_id: int,
    data: s.BlockIn,
    principal: Principal = Depends(require("customers.edit")),
    session: AsyncSession = Depends(get_session),
):
    customer = await service.get_customer_scoped(session, principal, customer_id, "customers.edit", lock=True)
    await service.set_blocked(session, principal, customer, True, data.reason)
    await session.commit()
    return customer


@customers_router.post("/{customer_id}/unblock", response_model=s.CustomerOut)
async def unblock_customer(
    customer_id: int,
    data: s.BlockIn,
    principal: Principal = Depends(require("customers.edit")),
    session: AsyncSession = Depends(get_session),
):
    customer = await service.get_customer_scoped(session, principal, customer_id, "customers.edit", lock=True)
    await service.set_blocked(session, principal, customer, False, data.reason)
    await session.commit()
    return customer


@customers_router.post("/{customer_id}/archive", response_model=s.CustomerOut)
async def archive_customer(
    customer_id: int,
    principal: Principal = Depends(require("customers.archive")),
    session: AsyncSession = Depends(get_session),
):
    return await _set_archived(session, principal, customer_id, True)


@customers_router.post("/{customer_id}/unarchive", response_model=s.CustomerOut)
async def unarchive_customer(
    customer_id: int,
    principal: Principal = Depends(require("customers.archive")),
    session: AsyncSession = Depends(get_session),
):
    return await _set_archived(session, principal, customer_id, False)


@customers_router.get("/{customer_id}/subscriptions", response_model=list[s.SubscriptionOut])
async def customer_subscriptions(
    customer_id: int,
    principal: Principal = Depends(require("customers.view")),
    session: AsyncSession = Depends(get_session),
):
    await service.get_customer_scoped(session, principal, customer_id, "customers.view")
    return (
        await session.scalars(
            select(Subscription).where(Subscription.customer_id == customer_id).order_by(Subscription.starts_at.desc())
        )
    ).all()


@customers_router.get("/{customer_id}/payments", response_model=list[s.PaymentOut])
async def customer_payments(
    customer_id: int,
    principal: Principal = Depends(require("payments.view")),
    session: AsyncSession = Depends(get_session),
):
    await service.get_customer_scoped(session, principal, customer_id, "payments.view")
    return (
        await session.scalars(select(Payment).where(Payment.customer_id == customer_id).order_by(Payment.id.desc()))
    ).all()


@customers_router.post("/{customer_id}/payments", response_model=s.PaymentOut, status_code=201)
async def create_payment(
    customer_id: int,
    data: s.PaymentCreate,
    principal: Principal = Depends(require("payments.create")),
    session: AsyncSession = Depends(get_session),
):
    if data.confirm and not principal.has("payments.confirm"):
        raise PermissionDenied("Confirming needs payments.confirm", details={"permission": "payments.confirm"})
    customer = await service.get_customer_scoped(session, principal, customer_id, "payments.create")
    if data.tariff_id is not None:
        await service.get_tariff(session, data.tariff_id)
    payload = data.model_dump(exclude={"confirm"})
    payload["currency"] = payload["currency"] or await get_value(session, "default_currency")
    payment = Payment(**payload, customer_id=customer.id, status="pending", created_by_id=principal.id)
    session.add(payment)
    await session.flush()
    record(session, actor_id=principal.id, action="payment.create", entity=payment, after=snapshot(payment))
    if data.confirm:
        await service.confirm_payment(session, principal, payment)
    await session.commit()
    return payment


# ----------------------------------------------------------------- payments


def _payment_filters(principal: Principal, provider: str | None, customer_id: int | None,
                     paid_from: datetime | None, paid_to: datetime | None, q: str | None) -> list:
    """Filters shared by the payment list and its summary (everything except status)."""
    where = [scope_filter(principal, "payments.view", Customer.attached_user_id, Customer.region)]
    if provider:
        where.append(Payment.provider == provider)
    if customer_id:
        where.append(Payment.customer_id == customer_id)
    if paid_from:
        where.append(func.coalesce(Payment.paid_at, Payment.created_at) >= paid_from)
    if paid_to:
        where.append(func.coalesce(Payment.paid_at, Payment.created_at) < paid_to)
    if q and q.strip():
        pattern = like(q.strip())
        where.append(or_(Customer.business_name.ilike(pattern), Customer.phone.ilike(pattern), Payment.note.ilike(pattern)))
    return where


@payments_router.get("/summary")
async def payments_summary(
    provider: s.Provider | None = None,
    customer_id: int | None = None,
    paid_from: datetime | None = None,
    paid_to: datetime | None = None,
    q: str | None = Query(None, max_length=200),
    principal: Principal = Depends(require("payments.view")),
    session: AsyncSession = Depends(get_session),
):
    """Counts and sums per status for the current filters, and this month's confirmed income."""
    where = _payment_filters(principal, provider, customer_id, paid_from, paid_to, q)
    rows = (await session.execute(
        select(Payment.status, Payment.currency, func.count(), func.sum(Payment.amount))
        .join(Customer, Customer.id == Payment.customer_id).where(*where)
        .group_by(Payment.status, Payment.currency)
    )).all()
    counts = {"pending": 0, "confirmed": 0, "cancelled": 0}
    sums: dict[str, dict[str, str]] = {"pending": {}, "confirmed": {}, "cancelled": {}}
    for st, cur, n, total in rows:
        counts[st] = counts.get(st, 0) + n
        sums.setdefault(st, {})[cur] = str(total or 0)

    tz = ZoneInfo(get_settings().timezone)
    now = datetime.now(tz)
    month_start = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    prev_start = (month_start - timedelta(days=1)).replace(day=1)
    scope = [scope_filter(principal, "payments.view", Customer.attached_user_id, Customer.region),
             Payment.status == "confirmed"]
    paid = func.coalesce(Payment.paid_at, Payment.created_at)

    async def income(start: datetime, end: datetime) -> tuple[dict[str, str], int]:
        res = (await session.execute(
            select(Payment.currency, func.count(), func.sum(Payment.amount))
            .join(Customer, Customer.id == Payment.customer_id)
            .where(*scope, paid >= start, paid < end).group_by(Payment.currency)
        )).all()
        return {cur: str(total or 0) for cur, _, total in res}, sum(n for _, n, _ in res)

    month, month_n = await income(month_start, now + timedelta(minutes=1))
    prev, prev_n = await income(prev_start, month_start)
    return {"counts": counts, "sums": sums,
            "month": {"sums": month, "count": month_n, "start": month_start.isoformat()},
            "prev_month": {"sums": prev, "count": prev_n}}


@payments_router.get("", response_model=Page[s.PaymentOut])
async def list_payments(
    status: str | None = Query(None, pattern="^(pending|confirmed|cancelled)$"),
    provider: s.Provider | None = None,
    customer_id: int | None = None,
    paid_from: datetime | None = None,
    paid_to: datetime | None = None,
    q: str | None = Query(None, max_length=200),
    page: Pagination = Depends(),
    principal: Principal = Depends(require("payments.view")),
    session: AsyncSession = Depends(get_session),
):
    stmt = (
        select(Payment, Customer.business_name)
        .join(Customer, Customer.id == Payment.customer_id)
        .where(*_payment_filters(principal, provider, customer_id, paid_from, paid_to, q))
        .order_by(Payment.id.desc())
    )
    if status:
        stmt = stmt.where(Payment.status == status)
    total = await session.scalar(select(func.count()).select_from(stmt.order_by(None).subquery()))
    rows = (await session.execute(stmt.limit(page.limit).offset(page.offset))).all()
    items = [s.PaymentOut.model_validate(p).model_copy(update={"customer_name": name}) for p, name in rows]
    return {"items": items, "total": total or 0, "limit": page.limit, "offset": page.offset}


async def _get_payment(session: AsyncSession, payment_id: int) -> Payment:
    payment = await session.get(Payment, payment_id, with_for_update=True)
    if payment is None:
        raise NotFound("Payment not found", code="payment_not_found")
    return payment


@payments_router.post("/{payment_id}/confirm", response_model=s.PaymentOut)
async def confirm_payment(
    payment_id: int,
    principal: Principal = Depends(require("payments.confirm")),
    session: AsyncSession = Depends(get_session),
):
    payment = await _get_payment(session, payment_id)
    await service.confirm_payment(session, principal, payment)
    await session.commit()
    return payment


@payments_router.post("/{payment_id}/cancel", response_model=s.PaymentOut)
async def cancel_payment(
    payment_id: int,
    data: s.PaymentCancelIn,
    principal: Principal = Depends(require("payments.confirm")),
    session: AsyncSession = Depends(get_session),
):
    payment = await _get_payment(session, payment_id)
    await service.cancel_payment(session, principal, payment, data.reason)
    await session.commit()
    return payment

