import csv
import io
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import json
import mimetypes
import uuid
from decimal import Decimal, InvalidOperation
from pathlib import Path

from fastapi import APIRouter, Depends, File, Form, Query, Request, UploadFile
from fastapi.responses import FileResponse, StreamingResponse
from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.approval import owner_ok
from app.core.confirm import password_confirmed
from app.core.config import get_settings
from app.core.db import get_session, utcnow
from app.core.deps import Principal, require, scope_filter
from app.core.errors import BusinessRuleError, NotFound, PermissionDenied
from app.core.query import like, paginate
from app.core.schemas import Page, Pagination
from app.modules.audit.service import record, snapshot
from app.modules.customers import schemas as s
from app.modules.customers import service
from app.modules.customers.models import Customer, CustomerContract, Payment, Subscription, Tariff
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
    stmt = select(Tariff).where(Tariff.deleted_at.is_(None)).order_by(Tariff.position, Tariff.months, Tariff.id)
    if not include_inactive:
        stmt = stmt.where(Tariff.is_active)
    return (await session.scalars(stmt)).all()


@tariffs_router.post("", response_model=s.TariffOut, status_code=201)
async def create_tariff(
    data: s.TariffIn,
    principal: Principal = Depends(require("tariffs.manage")),
    session: AsyncSession = Depends(get_session),
    _ok: None = Depends(owner_ok("tariff.create")),
):
    tariff = Tariff(**{**data.model_dump(), "prices": service.prices_json(data.prices)})
    session.add(tariff)
    await session.flush()
    record(session, actor_id=principal.id, action="tariff.create", entity=tariff, after=snapshot(tariff))
    await session.commit()
    return tariff


@tariffs_router.delete("/{tariff_id}", status_code=204)
async def delete_tariff(
    tariff_id: int,
    principal: Principal = Depends(require("tariffs.manage")),
    session: AsyncSession = Depends(get_session),
    _ok: None = Depends(owner_ok("tariff.delete")),
):
    """A tariff nobody ever used is removed for good. One that old subscriptions or payments name stays in the
    database for that history, but disappears from settings, price lists and every choice of tariff."""
    tariff = await service.get_tariff(session, tariff_id)
    used = any([
        await session.scalar(select(Subscription.id).where(Subscription.tariff_id == tariff.id).limit(1)),
        await session.scalar(select(Payment.id).where(Payment.tariff_id == tariff.id).limit(1)),
        await session.scalar(select(Customer.id).where(Customer.tariff_id == tariff.id).limit(1)),
    ])
    record(session, actor_id=principal.id, action="tariff.delete", entity=tariff, before=snapshot(tariff),
           meta={"kept_for_history": bool(used)})
    if used:
        tariff.deleted_at, tariff.is_active = utcnow(), False
    else:
        await session.delete(tariff)
    await session.commit()


@tariffs_router.patch("/{tariff_id}", response_model=s.TariffOut)
async def update_tariff(
    tariff_id: int,
    data: s.TariffUpdate,
    principal: Principal = Depends(require("tariffs.manage")),
    session: AsyncSession = Depends(get_session),
    _ok: None = Depends(owner_ok("tariff.update")),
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


BUCKETS = (("1-7", 0, 7), ("8-30", 8, 30), ("31-60", 31, 60), ("60+", 61, None))
SOON_DAYS = 7


async def _debtors(session, principal, region, attached_user_id, product, min_days, max_days=None, q=None, view="overdue"):
    """Overdue customers (or, with view="soon", those whose payment falls due within a week)."""
    now = utcnow()
    where = [
        scope_filter(principal, "customers.view", Customer.attached_user_id, Customer.region),
        Customer.archived_at.is_(None),
    ]
    if view == "soon":
        where += [Customer.subscription_status.in_(("active", "trial")),
                  Customer.next_payment_at.is_not(None),
                  Customer.next_payment_at <= now + timedelta(days=SOON_DAYS)]
    else:
        where.append(Customer.subscription_status == "overdue")
    stmt = (
        select(Customer, Tariff)
        .outerjoin(Tariff, Tariff.id == Customer.tariff_id)
        .where(*where)
        .order_by(Customer.next_payment_at.asc(), Customer.id)
    )
    if region:
        stmt = stmt.where(Customer.region == region)
    if attached_user_id:
        stmt = stmt.where(Customer.attached_user_id == attached_user_id)
    if product:
        stmt = stmt.where(Customer.product == product)
    if q and q.strip():
        p = like(q.strip())
        stmt = stmt.where(or_(Customer.business_name.ilike(p), Customer.owner_name.ilike(p), Customer.phone.ilike(p)))
    rows = []
    for customer, tariff in (await session.execute(stmt)).all():
        if view == "soon":
            days = (now - customer.next_payment_at).days  # negative: days left
        else:
            days = max(0, (now - customer.next_payment_at).days) if customer.next_payment_at else 0
            if min_days and days < min_days:
                continue
            if max_days is not None and days > max_days:
                continue
        rows.append((customer, tariff, days))
    ids = [c.id for c, _, _ in rows]
    last: dict[int, dict] = {}
    pending: dict[int, dict] = {}
    if ids:
        lp = (
            select(Payment.customer_id, Payment.amount, Payment.currency, Payment.paid_at)
            .distinct(Payment.customer_id)
            .where(Payment.customer_id.in_(ids), Payment.status == "confirmed", Payment.kind == "subscription")
            .order_by(Payment.customer_id, Payment.paid_at.desc().nulls_last(), Payment.id.desc())
        )
        for cid, amount, currency, paid_at in (await session.execute(lp)).all():
            last[cid] = {"amount": amount, "currency": currency, "paid_at": paid_at}
        pp = (
            select(Payment.customer_id, Payment.currency, func.count(), func.sum(Payment.amount))
            .where(Payment.customer_id.in_(ids), Payment.status == "pending")
            .group_by(Payment.customer_id, Payment.currency)
        )
        for cid, currency, n, total in (await session.execute(pp)).all():
            if cid in pending:  # a second currency: count it, the amount stays in the first one
                pending[cid]["count"] += n
            else:
                pending[cid] = {"count": n, "amount": total, "currency": currency}
    result = []
    for customer, tariff, days in rows:
        amount, currency = service.expected_payment(customer, tariff)
        result.append(
            s.DebtorOut(
                customer=s.CustomerOut.model_validate(customer),
                days_overdue=days,
                expected_amount=amount,
                currency=currency,
                tariff_name=tariff.name if tariff else None,
                last_payment=last.get(customer.id),
                pending=pending.get(customer.id),
            )
        )
    return result


def _bucket_range(bucket: str | None) -> tuple[int, int | None]:
    for key, lo, hi in BUCKETS:
        if key == bucket:
            return lo, hi
    return 0, None


@customers_router.get("/debtors", response_model=list[s.DebtorOut])
async def list_debtors(
    region: str | None = None,
    attached_user_id: int | None = None,
    product: str | None = None,
    min_days: int = Query(0, ge=0),
    bucket: str | None = Query(None, pattern="^(1-7|8-30|31-60|60\\+)$"),
    q: str | None = Query(None, max_length=200),
    view: str = Query("overdue", pattern="^(overdue|soon)$"),
    principal: Principal = Depends(require("customers.view")),
    session: AsyncSession = Depends(get_session),
):
    lo, hi = _bucket_range(bucket)
    return await _debtors(session, principal, region, attached_user_id, product, max(min_days, lo), hi, q, view)


def _add(sums: dict, amount, currency) -> None:
    if amount is not None and currency:
        sums[currency] = sums.get(currency, 0) + amount


@customers_router.get("/debtors/summary")
async def debtors_summary(
    region: str | None = None,
    attached_user_id: int | None = None,
    product: str | None = None,
    q: str | None = Query(None, max_length=200),
    principal: Principal = Depends(require("customers.view")),
    session: AsyncSession = Depends(get_session),
) -> dict:
    """Totals for the debtors page: by age of the debt, by owner, what is waiting and what falls due soon."""
    overdue = await _debtors(session, principal, region, attached_user_id, product, 0, None, q)
    soon = await _debtors(session, principal, region, attached_user_id, product, 0, None, q, view="soon")
    sums: dict = {}
    buckets = {k: {"key": k, "count": 0, "sums": {}} for k, _, _ in BUCKETS}
    owners: dict = {}
    pend = {"count": 0, "customers": 0, "sums": {}}
    no_price = 0
    for d in overdue:
        _add(sums, d.expected_amount, d.currency)
        if d.expected_amount is None:
            no_price += 1
        for k, lo, hi in BUCKETS:
            if d.days_overdue >= lo and (hi is None or d.days_overdue <= hi):
                buckets[k]["count"] += 1
                _add(buckets[k]["sums"], d.expected_amount, d.currency)
                break
        o = owners.setdefault(d.customer.attached_user_id, {"user_id": d.customer.attached_user_id, "count": 0, "sums": {}})
        o["count"] += 1
        _add(o["sums"], d.expected_amount, d.currency)
        if d.pending:
            pend["count"] += d.pending["count"]
            pend["customers"] += 1
            _add(pend["sums"], d.pending["amount"], d.pending["currency"])
    soon_sums: dict = {}
    for d in soon:
        _add(soon_sums, d.expected_amount, d.currency)
    days = [d.days_overdue for d in overdue]
    return {
        "count": len(overdue),
        "sums": {k: str(v) for k, v in sums.items()},
        "avg_days": round(sum(days) / len(days)) if days else 0,
        "max_days": max(days) if days else 0,
        "no_price": no_price,
        "buckets": [{**b, "sums": {k: str(v) for k, v in b["sums"].items()}} for b in buckets.values()],
        "owners": sorted(
            ({**o, "sums": {k: str(v) for k, v in o["sums"].items()}} for o in owners.values()),
            key=lambda o: -o["count"],
        ),
        "pending": {**pend, "sums": {k: str(v) for k, v in pend["sums"].items()}},
        "soon": {"count": len(soon), "sums": {k: str(v) for k, v in soon_sums.items()}},
    }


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
    bucket: str | None = Query(None, pattern="^(1-7|8-30|31-60|60\\+)$"),
    q: str | None = Query(None, max_length=200),
    lang: str = "ru",
    principal: Principal = Depends(require("export.data")),
    session: AsyncSession = Depends(get_session),
):
    if not principal.has("customers.view"):
        raise PermissionDenied(details={"permission": "customers.view"})
    lo, hi = _bucket_range(bucket)
    rows = await _debtors(session, principal, region, attached_user_id, product, max(min_days, lo), hi, q)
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
    _ok: None = Depends(owner_ok("customer.update")),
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
    _ok: None = Depends(owner_ok("customer.block")),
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
    _ok: None = Depends(owner_ok("customer.unblock")),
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
    _ok: None = Depends(owner_ok("customer.archive")),
):
    return await _set_archived(session, principal, customer_id, True)


@customers_router.post("/{customer_id}/unarchive", response_model=s.CustomerOut)
async def unarchive_customer(
    customer_id: int,
    principal: Principal = Depends(require("customers.archive")),
    session: AsyncSession = Depends(get_session),
    _ok: None = Depends(owner_ok("customer.unarchive")),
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


@customers_router.put("/{customer_id}/install-fee", response_model=s.CustomerOut)
async def put_install_fee(
    customer_id: int,
    data: s.InstallFeeIn,
    request: Request,
    principal: Principal = Depends(require("customers.edit")),
    session: AsyncSession = Depends(get_session),
    _ok: None = Depends(owner_ok("customer.install_fee")),
):
    """What the customer paid for the installation (0 allowed), kept apart from the subscription."""
    if not principal.has("payments.create"):
        raise PermissionDenied(details={"permission": "payments.create"})
    customer = await service.get_customer_scoped(session, principal, customer_id, "customers.edit", lock=True)
    old = customer.install_fee or Decimal(0)
    if old > 0 and (Decimal(data.amount) != old or data.currency != (customer.install_fee_currency or customer.currency)):
        # money already booked is being lowered, moved or cancelled: the person confirms with their password
        await password_confirmed(request, principal, session)
    await service.set_install_fee(session, principal, customer, data.amount, data.currency,
                                  provider=data.provider, account_id=data.account_id)
    await session.commit()
    return customer


# ------------------------------------------------------------------ contracts
CONTRACT_MAX = 15 * 1024 * 1024
CONTRACT_TYPES = {"application/pdf", "image/jpeg", "image/png", "image/webp", "image/heic",
                  "application/msword", "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                  "application/vnd.ms-excel", "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"}
CONTRACT_EXT = {".pdf", ".jpg", ".jpeg", ".png", ".webp", ".heic", ".doc", ".docx", ".xls", ".xlsx"}


def _contracts_dir() -> Path:
    d = Path(get_settings().files_dir).parent / "contracts"
    d.mkdir(parents=True, exist_ok=True)
    return d


@customers_router.get("/{customer_id}/contracts", response_model=list[s.ContractOut])
async def list_contracts(customer_id: int, principal: Principal = Depends(require("customers.view")),
                         session: AsyncSession = Depends(get_session)):
    await service.get_customer_scoped(session, principal, customer_id, "customers.view")
    return (await session.scalars(select(CustomerContract).where(CustomerContract.customer_id == customer_id)
                                  .order_by(CustomerContract.id.desc()))).all()


@customers_router.post("/{customer_id}/contracts", response_model=s.ContractOut, status_code=201)
async def add_contract(
    customer_id: int,
    number: str | None = Form(None, max_length=64),
    signed_at: datetime | None = Form(None),
    amount: str | None = Form(None, max_length=20),
    currency: s.Currency | None = Form(None),
    services: str = Form("[]", max_length=4000, description="JSON list of service codes or names"),
    notes: str | None = Form(None, max_length=4000),
    file: UploadFile | None = File(None),
    principal: Principal = Depends(require("customers.edit")),
    session: AsyncSession = Depends(get_session),
):
    customer = await service.get_customer_scoped(session, principal, customer_id, "customers.edit")
    try:
        svc = json.loads(services or "[]")
        assert isinstance(svc, list) and len(svc) <= 40
        svc = [str(x).strip()[:120] for x in svc if str(x).strip()]
    except (ValueError, AssertionError):
        raise BusinessRuleError("Services must be a list", code="invalid_services")
    value = None
    if amount not in (None, ""):
        try:
            value = Decimal(amount.replace(" ", "").replace(",", "."))
        except InvalidOperation:
            raise BusinessRuleError("Amount is not a number", code="invalid_amount")
        if value < 0 or value > Decimal("999999999999"):
            raise BusinessRuleError("Amount is out of range", code="invalid_amount")
    if not any([number, signed_at, value is not None, svc, notes, file]):
        raise BusinessRuleError("The contract is empty", code="contract_empty")
    contract = CustomerContract(customer_id=customer.id, number=(number or "").strip() or None, signed_at=signed_at,
                                amount=value, currency=currency if value is not None else None, services=svc,
                                notes=(notes or "").strip() or None, created_by_id=principal.id)
    if file is not None and file.filename:
        ext = Path(file.filename).suffix.lower()
        mime = file.content_type or mimetypes.guess_type(file.filename)[0] or ""
        if ext not in CONTRACT_EXT or (mime and mime not in CONTRACT_TYPES and mime != "application/octet-stream"):
            raise BusinessRuleError("This file type is not accepted", code="file_type")
        data = await file.read(CONTRACT_MAX + 1)
        if len(data) > CONTRACT_MAX:
            raise BusinessRuleError("The file is too large", code="file_too_large", details={"max_mb": 15})
        if not data:
            raise BusinessRuleError("The file is empty", code="file_empty")
        stored = _contracts_dir() / f"{customer.id}-{uuid.uuid4().hex}{ext}"
        stored.write_bytes(data)
        contract.file_name = Path(file.filename).name[:200]
        contract.file_path = stored.name
        contract.file_size = len(data)
        contract.file_mime = mime or mimetypes.guess_type(file.filename)[0]
    session.add(contract)
    await session.flush()
    record(session, actor_id=principal.id, action="contract.create", entity_type="customers", entity_id=customer.id,
           after={"number": contract.number, "amount": str(value) if value is not None else None,
                  "currency": contract.currency, "services": svc, "file": contract.file_name})
    await session.commit()
    return contract


async def _contract(session: AsyncSession, principal: Principal, contract_id: int, perm: str) -> CustomerContract:
    contract = await session.get(CustomerContract, contract_id)
    if contract is None:
        raise NotFound("Contract not found", code="contract_not_found")
    await service.get_customer_scoped(session, principal, contract.customer_id, perm)
    return contract


@customers_router.get("/contracts/{contract_id}/file")
async def contract_file(contract_id: int, principal: Principal = Depends(require("customers.view")),
                        session: AsyncSession = Depends(get_session)):
    contract = await _contract(session, principal, contract_id, "customers.view")
    path = _contracts_dir() / (contract.file_path or "")
    if not contract.file_path or not path.is_file():
        raise NotFound("No file", code="file_not_found")
    record(session, actor_id=principal.id, action="contract.download", entity_type="customers",
           entity_id=contract.customer_id, meta={"contract": contract.id, "file": contract.file_name})
    await session.commit()
    return FileResponse(path, media_type=contract.file_mime or "application/octet-stream", filename=contract.file_name)


@customers_router.delete("/contracts/{contract_id}", status_code=204)
async def delete_contract(contract_id: int, principal: Principal = Depends(require("customers.edit")),
                          session: AsyncSession = Depends(get_session),
                          _ok: None = Depends(owner_ok("contract.delete"))):
    contract = await _contract(session, principal, contract_id, "customers.edit")
    record(session, actor_id=principal.id, action="contract.delete", entity_type="customers",
           entity_id=contract.customer_id, before={"number": contract.number, "file": contract.file_name})
    if contract.file_path:
        (_contracts_dir() / contract.file_path).unlink(missing_ok=True)
    await session.delete(contract)
    await session.commit()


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
    _ok: None = Depends(owner_ok("payment.create")),
):
    if data.confirm and not principal.has("payments.confirm"):
        raise PermissionDenied("Confirming needs payments.confirm", details={"permission": "payments.confirm"})
    customer = await service.get_customer_scoped(session, principal, customer_id, "payments.create")
    if data.tariff_id is not None:
        await service.get_tariff(session, data.tariff_id)
    from app.modules.accounts.router import resolve_account

    payload = data.model_dump(exclude={"confirm", "bonus_months"})
    payload["account_id"] = await resolve_account(session, data.account_id)
    payload["currency"] = payload["currency"] or await get_value(session, "default_currency")
    tariff_fixed = False
    if data.kind == "installation":  # a setup fee has no tariff or months
        payload["tariff_id"], payload["months"] = None, None
    elif data.tariff_id is not None:
        # The price, the period and the free months of a plan are set once, in Settings > Plans;
        # whoever takes the money cannot change them here.
        tariff = await service.get_tariff(session, data.tariff_id)
        cost = await service.plan_amount(session, tariff, payload["currency"], customer.users_count)
        if cost is None:
            raise BusinessRuleError("This plan has no price in this currency; set it in Settings",
                                    code="tariff_no_price", details={"currency": payload["currency"]})
        payload["amount"], payload["months"] = cost["total"], tariff.months
        tariff_fixed = True
    payment = Payment(**payload, customer_id=customer.id, status="pending", created_by_id=principal.id)
    # Without a plan (an API call with bare months) a bonus may still be given; with a plan it is the plan's.
    payment.bonus_chosen = not tariff_fixed and data.bonus_months is not None and data.kind != "installation"
    payment.bonus_months = data.bonus_months or 0 if payment.bonus_chosen else 0
    session.add(payment)
    await session.flush()
    record(session, actor_id=principal.id, action="payment.create", entity=payment, after=snapshot(payment))
    if data.confirm:
        await service.confirm_payment(session, principal, payment)
    await session.commit()
    return payment


# ----------------------------------------------------------------- payments


def _payment_filters(principal: Principal, provider: str | None, customer_id: int | None,
                     paid_from: datetime | None, paid_to: datetime | None, q: str | None, kind: str | None = None) -> list:
    """Filters shared by the payment list and its summary (everything except status)."""
    where = [scope_filter(principal, "payments.view", Customer.attached_user_id, Customer.region)]
    if kind:
        where.append(Payment.kind == kind)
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


@customers_router.get("/{customer_id}/plan-prices")
async def plan_prices(customer_id: int, currency: str = Query(..., min_length=3, max_length=3),
                      principal: Principal = Depends(require("payments.create")),
                      session: AsyncSession = Depends(get_session)) -> list[dict]:
    """What each active plan costs this customer in `currency`, extra staff accounts included."""
    customer = await service.get_customer_scoped(session, principal, customer_id, "payments.create")
    rows = (await session.scalars(select(Tariff).where(Tariff.is_active.is_(True), Tariff.is_trial.is_(False),
                                                         Tariff.deleted_at.is_(None), Tariff.months > 0)
                                  .order_by(Tariff.months, Tariff.position))).all()
    out = []
    for t in rows:
        cost = await service.plan_amount(session, t, currency.upper(), customer.users_count)
        out.append(cost or {"tariff_id": t.id, "months": t.months, "bonus_months": t.bonus_months or 0, "total": None,
                            "currency": currency.upper()})
    return out


@payments_router.get("/summary")
async def payments_summary(
    provider: s.Provider | None = None,
    customer_id: int | None = None,
    paid_from: datetime | None = None,
    paid_to: datetime | None = None,
    q: str | None = Query(None, max_length=200),
    kind: s.PaymentKind | None = None,
    principal: Principal = Depends(require("payments.view")),
    session: AsyncSession = Depends(get_session),
):
    """Counts and sums per status for the current filters, and this month's confirmed income."""
    where = _payment_filters(principal, provider, customer_id, paid_from, paid_to, q, kind)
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
    kind: s.PaymentKind | None = None,
    page: Pagination = Depends(),
    principal: Principal = Depends(require("payments.view")),
    session: AsyncSession = Depends(get_session),
):
    stmt = (
        select(Payment, Customer.business_name)
        .join(Customer, Customer.id == Payment.customer_id)
        .where(*_payment_filters(principal, provider, customer_id, paid_from, paid_to, q, kind))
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


MAX_RECEIPT = 10 * 1024 * 1024


async def store_receipt(session: AsyncSession, payment: Payment, data: bytes, name: str | None, user_id: int | None) -> None:
    """Keep a photo or PDF as the payment's receipt (also used by the bot)."""
    from app.modules.chats.avatars import image_mime
    from app.modules.integrations import files

    if len(data) > MAX_RECEIPT:
        raise files.FileTooLarge("The file is larger than 10 MB")
    mime = image_mime(data) or ("application/pdf" if data[:5] == b"%PDF-" else None)
    if mime is None:
        raise BusinessRuleError("Send a photo (JPG, PNG, WebP) or a PDF", code="bad_receipt")
    stored = await files.save(session, data, conversation_id=f"payment:{payment.id}",
                              kind="photo" if mime.startswith("image/") else "document",
                              mime=mime, name=name or "receipt", direction="receipt", created_by_id=user_id)
    payment.receipt_key = stored.key


@payments_router.put("/{payment_id}/receipt", response_model=s.PaymentOut)
async def set_payment_receipt(
    payment_id: int,
    file: UploadFile = File(...),
    principal: Principal = Depends(require("payments.create")),
    session: AsyncSession = Depends(get_session),
):
    """The receipt of a payment: a photo or a PDF, up to 10 MB."""
    payment = await _get_payment(session, payment_id)
    await service.get_customer_scoped(session, principal, payment.customer_id, "payments.create")
    await store_receipt(session, payment, await file.read(MAX_RECEIPT + 1), file.filename, principal.id)
    record(session, actor_id=principal.id, action="payment.receipt", entity=payment)
    await session.commit()
    return payment


@payments_router.post("/{payment_id}/confirm", response_model=s.PaymentOut)
async def confirm_payment(
    payment_id: int,
    principal: Principal = Depends(require("payments.confirm")),
    session: AsyncSession = Depends(get_session),
    _ok: None = Depends(owner_ok("payment.confirm")),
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
    _ok: None = Depends(owner_ok("payment.cancel")),
):
    payment = await _get_payment(session, payment_id)
    await service.cancel_payment(session, principal, payment, data.reason)
    await session.commit()
    return payment

