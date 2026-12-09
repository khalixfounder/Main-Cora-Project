from datetime import datetime, timedelta
from decimal import Decimal

from sqlalchemy import and_, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.dates import add_months
from app.core.db import utcnow
from app.core.deps import Principal, scope_filter
from app.core.errors import BusinessRuleError, NotFound
from app.modules.audit.service import record, snapshot
from app.modules.auth.models import RolePermission, User, UserRole
from app.modules.customers.models import Customer, Payment, Subscription, Tariff
from app.modules.notifications.service import notify, notify_many
from app.modules.settings.service import get_value

ACTIVE_BILLING = ("trial", "active")


async def plan_amount(session: AsyncSession, tariff: Tariff | None, currency: str | None,
                      users: int | None) -> dict | None:
    """What a plan costs this customer: the plan's price covers `users_included` staff accounts;
    each one above adds a monthly fee (set in Settings, else the plan's per-user share) for every paid month.
    Free bonus months never cost extra. None when the plan has no price in this currency."""
    base = price_in(tariff, currency)
    if base is None:
        return None
    included = int(await get_value(session, "users_included") or 0)
    extra_users = max(0, (users or 0) - included) if included else 0
    set_price = (await get_value(session, "extra_user_prices") or {}).get(currency)
    months = max(1, tariff.months or 1)
    if set_price not in (None, ""):
        per_user = Decimal(str(set_price))
        auto = False
    else:
        per_user = (base / months / included) if included else Decimal(0)
        auto = True
    per_user = per_user.quantize(Decimal("0.01"))
    extra = (per_user * extra_users * months).quantize(Decimal("0.01"))
    return {"tariff_id": tariff.id, "months": months, "bonus_months": tariff.bonus_months or 0,
            "base": base.quantize(Decimal("0.01")), "users": users or 0, "users_included": included,
            "extra_users": extra_users, "per_user_month": per_user, "per_user_auto": auto,
            "extra": extra, "total": (base + extra).quantize(Decimal("0.01")), "currency": currency}


def price_in(tariff: Tariff | None, currency: str | None) -> Decimal | None:
    """Tariff price in `currency`: the per-currency price, else the base price if it is that currency."""
    if tariff is None or not currency:
        return None
    value = (tariff.prices or {}).get(currency)
    if value not in (None, ""):
        amount = Decimal(str(value))
        return amount if amount > 0 else None
    if tariff.currency == currency and tariff.price and tariff.price > 0:
        return tariff.price
    return None


def expected_payment(customer: Customer, tariff: Tariff | None) -> tuple[Decimal | None, str | None]:
    """What the customer is expected to pay next, in their own currency when the tariff has that price."""
    if tariff is None:
        return None, None
    amount = price_in(tariff, customer.currency)
    if amount is not None:
        return amount, customer.currency
    if tariff.price and tariff.price > 0:
        return tariff.price, tariff.currency
    return None, None


def prices_json(prices: dict | None) -> dict:
    """Decimals -> strings for the JSONB column; zero or empty prices are dropped."""
    return {cur: str(v) for cur, v in (prices or {}).items() if v is not None and Decimal(str(v)) > 0}


async def get_tariff(session: AsyncSession, tariff_id: int | None) -> Tariff | None:
    if tariff_id is None:
        return None
    tariff = await session.get(Tariff, tariff_id)
    if tariff is None or tariff.deleted_at is not None:
        raise NotFound("Tariff not found", code="tariff_not_found")
    return tariff


async def ensure_user(session: AsyncSession, user_id: int) -> User:
    user = await session.get(User, user_id)
    if user is None or not user.is_active:
        raise BusinessRuleError("Responsible user not found or inactive", code="invalid_user")
    return user


async def get_customer_scoped(
    session: AsyncSession, principal: Principal, customer_id: int, permission: str, lock: bool = False
) -> Customer:
    stmt = select(Customer).where(
        Customer.id == customer_id,
        scope_filter(principal, permission, Customer.attached_user_id, Customer.region),
    )
    if lock:
        stmt = stmt.with_for_update()
    customer = await session.scalar(stmt)
    if customer is None:
        raise NotFound("Customer not found", code="customer_not_found")
    return customer


async def create_customer(session: AsyncSession, principal: Principal, data: dict) -> Customer:
    now = utcnow()
    tariff = await get_tariff(session, data.get("tariff_id"))
    attached_user_id = data.get("attached_user_id") or principal.id
    await ensure_user(session, attached_user_id)

    next_payment_at = data.pop("next_payment_at", None)
    sub_status = data.pop("subscription_status", None)
    install_fee = data.pop("install_fee", None)
    install_currency = data.pop("install_fee_currency", None)
    install_provider = data.pop("install_fee_provider", None)
    install_account = data.pop("install_fee_account_id", None)
    # The free trial runs from the installation day.
    data["installed_at"] = data.get("installed_at") or now
    data["installed_by_id"] = data.get("installed_by_id") or principal.id
    if data["installed_by_id"] != principal.id:
        await ensure_user(session, data["installed_by_id"])
    trial_start = data["installed_at"]
    data["currency"] = data.get("currency") or await get_value(session, "default_currency")
    customer = Customer(
        **{**data, "attached_user_id": attached_user_id, "created_by_id": principal.id},
        created_at=now,
        updated_at=now,
    )
    if data.get("extra") is None:
        customer.extra = {}
    session.add(customer)

    trial: Subscription | None = None
    if next_payment_at is not None:
        customer.next_payment_at = next_payment_at
        customer.subscription_status = sub_status or "active"
    else:
        days = (tariff.trial_days if tariff and tariff.is_trial and tariff.trial_days else None) or int(
            await get_value(session, "trial_days")
        )
        customer.next_payment_at = trial_start + timedelta(days=days)
        # An installation entered late may already be past its trial.
        customer.subscription_status = "trial" if customer.next_payment_at > now else "overdue"
        trial = Subscription(
            tariff_id=tariff.id if tariff else None,
            starts_at=trial_start,
            ends_at=customer.next_payment_at,
            months=0,
            amount=0,
            currency=customer.currency,
            is_trial=True,
        )
    if customer.status == "blocked" or customer.subscription_status == "blocked":
        customer.blocked_at = now
    await session.flush()
    if trial is not None:
        trial.customer_id = customer.id
        session.add(trial)
    if install_fee is not None:
        await set_install_fee(session, principal, customer, install_fee, install_currency or customer.currency, audit=False,
                              provider=install_provider, account_id=install_account)
    record(session, actor_id=principal.id, action="customer.create", entity=customer, after=snapshot(customer))
    if attached_user_id != principal.id:
        await notify(
            session,
            user_id=attached_user_id,
            type="customer.attached",
            title=f"Вам закреплена установка: {customer.business_name}",
            params={"name": customer.business_name},
            entity_type="customer",
            entity_id=customer.id,
        )
    return customer


def apply_status_side_effects(customer: Customer, now: datetime) -> None:
    blocked = customer.status == "blocked" or customer.subscription_status == "blocked"
    if blocked and customer.blocked_at is None:
        customer.blocked_at = now
    elif not blocked:
        customer.blocked_at = None


async def set_blocked(session: AsyncSession, principal: Principal, customer: Customer, blocked: bool,
                      reason: str | None) -> None:
    now = utcnow()
    before = snapshot(customer)
    if blocked:
        customer.status = "blocked"
        customer.subscription_status = "blocked"
    else:
        customer.status = "active"
        has_paid = await session.scalar(
            select(func.count()).select_from(Subscription).where(
                Subscription.customer_id == customer.id, Subscription.is_trial.is_(False)
            )
        )
        if customer.next_payment_at is None or customer.next_payment_at < now:
            customer.subscription_status = "overdue"
        else:
            customer.subscription_status = "active" if has_paid else "trial"
    apply_status_side_effects(customer, now)
    record(session, actor_id=principal.id, action="customer.block" if blocked else "customer.unblock",
           entity=customer, before=before, after=snapshot(customer), meta={"reason": reason} if reason else None)


async def set_install_fee(session: AsyncSession, principal: Principal, customer: Customer, amount: Decimal,
                          currency: str, audit: bool = True, provider: str | None = None,
                          account_id: int | None = None) -> Payment | None:
    """Record what was paid for the installation itself: one confirmed "installation" payment,
    kept apart from the subscription (it never moves the paid-until date). 0 means nothing was paid."""
    from app.modules.accounts.router import resolve_account  # noqa: PLC0415  (accounts imports customers)

    now = utcnow()
    amount = Decimal(amount).quantize(Decimal("0.01"))
    before = snapshot(customer)
    customer.install_fee = amount
    customer.install_fee_currency = currency
    payment = await session.scalar(select(Payment).where(
        Payment.customer_id == customer.id, Payment.kind == "installation", Payment.status == "confirmed")
        .order_by(Payment.id.desc()).with_for_update())
    if amount > 0:
        account = await resolve_account(session, account_id) if (account_id or payment is None) else None
        if payment is None:
            payment = Payment(customer_id=customer.id, kind="installation", status="confirmed", provider=provider or "manual",
                              account_id=account,
                              amount=amount, currency=currency, paid_at=customer.installed_at or now,
                              confirmed_by_id=principal.id, confirmed_at=now, created_by_id=principal.id,
                              note="Ustanovka to'lovi")
            session.add(payment)
            await session.flush()
            record(session, actor_id=principal.id, action="payment.create", entity=payment, after=snapshot(payment))
        elif (payment.amount != amount or payment.currency != currency
              or (provider and payment.provider != provider) or (account and payment.account_id != account)):
            pb = snapshot(payment)
            payment.amount, payment.currency = amount, currency
            if provider:
                payment.provider = provider
            if account:
                payment.account_id = account
            record(session, actor_id=principal.id, action="payment.update", entity=payment, before=pb, after=snapshot(payment))
    elif payment is not None:
        pb = snapshot(payment)
        payment.status = "cancelled"
        record(session, actor_id=principal.id, action="payment.cancel", entity=payment, before=pb, after=snapshot(payment),
               meta={"reason": "install_fee_zero"})
        payment = None
    if audit:
        record(session, actor_id=principal.id, action="customer.install_fee", entity=customer, before=before,
               after=snapshot(customer))
    return payment


async def confirm_payment(session: AsyncSession, principal: Principal, payment: Payment) -> Subscription | None:
    if payment.status != "pending":
        raise BusinessRuleError("Payment is not pending", code="payment_not_pending")
    if payment.kind == "installation":
        # a setup fee: confirmed as money received, the subscription is not touched
        before_payment = snapshot(payment)
        now = utcnow()
        payment.status, payment.paid_at = "confirmed", payment.paid_at or now
        payment.confirmed_by_id, payment.confirmed_at = principal.id, now
        record(session, actor_id=principal.id, action="payment.confirm", entity=payment,
               before=before_payment, after=snapshot(payment))
        return None
    customer = await session.get(Customer, payment.customer_id, with_for_update=True)
    tariff = await get_tariff(session, payment.tariff_id or customer.tariff_id)
    months = payment.months or (tariff.months if tariff and tariff.months else 1)
    # The tariff's free months come with its full period only (not with a custom number of months).
    if getattr(payment, "bonus_chosen", False) or payment.bonus_months:
        bonus = payment.bonus_months or 0  # set by hand in the payment dialog
    else:
        bonus = tariff.bonus_months if tariff and not tariff.is_trial and months == tariff.months else 0
    now = utcnow()
    paid_at = payment.paid_at or now

    before_customer = snapshot(customer)
    before_payment = snapshot(payment)
    # Paying early extends from the current due date; paying late starts from today.
    base = customer.next_payment_at if customer.next_payment_at and customer.next_payment_at > paid_at else paid_at
    ends_at = add_months(base, months + bonus)

    payment.status = "confirmed"
    payment.paid_at = paid_at
    payment.months = months
    payment.bonus_months = bonus
    payment.tariff_id = tariff.id if tariff else None
    payment.confirmed_by_id = principal.id
    payment.confirmed_at = now

    sub = Subscription(
        customer_id=customer.id,
        tariff_id=payment.tariff_id,
        payment_id=payment.id,
        starts_at=base,
        ends_at=ends_at,
        months=months,
        bonus_months=bonus,
        amount=payment.amount,
        currency=payment.currency,
        is_trial=False,
    )
    session.add(sub)

    customer.next_payment_at = ends_at
    customer.subscription_status = "active"
    if tariff is not None:
        customer.tariff_id = tariff.id
    customer.currency = payment.currency
    if customer.status != "active":
        customer.status = "active"
    apply_status_side_effects(customer, now)

    record(session, actor_id=principal.id, action="payment.confirm", entity=payment,
           before=before_payment, after=snapshot(payment))
    record(session, actor_id=principal.id, action="customer.billing", entity=customer,
           before=before_customer, after=snapshot(customer), meta={"payment_id": payment.id})
    return sub


async def cancel_payment(session: AsyncSession, principal: Principal, payment: Payment, reason: str | None) -> None:
    if payment.status == "cancelled":
        raise BusinessRuleError("Payment already cancelled", code="payment_cancelled")
    before_payment = snapshot(payment)
    customer = await session.get(Customer, payment.customer_id, with_for_update=True)
    before_customer = snapshot(customer)
    was_confirmed = payment.status == "confirmed"
    payment.status = "cancelled"
    if reason:
        payment.note = f"{payment.note}\n{reason}" if payment.note else reason

    if was_confirmed:
        # Reversal: drop the period this payment bought and recompute the due date.
        sub = await session.scalar(select(Subscription).where(Subscription.payment_id == payment.id))
        if sub is not None:
            later = await session.scalar(
                select(func.count()).select_from(Subscription).where(
                    Subscription.customer_id == customer.id,
                    Subscription.starts_at >= sub.ends_at,
                    Subscription.id != sub.id,
                )
            )
            if later:
                raise BusinessRuleError(
                    "Cancel the later payments first", code="payment_has_later_periods"
                )
            await session.delete(sub)
            await session.flush()
            last_end = await session.scalar(
                select(func.max(Subscription.ends_at)).where(Subscription.customer_id == customer.id)
            )
            customer.next_payment_at = last_end
            if last_end is None or last_end < utcnow():
                if customer.subscription_status in ACTIVE_BILLING:
                    customer.subscription_status = "overdue"
            record(session, actor_id=principal.id, action="customer.billing", entity=customer,
                   before=before_customer, after=snapshot(customer), meta={"payment_id": payment.id})
    record(session, actor_id=principal.id, action="payment.cancel", entity=payment,
           before=before_payment, after=snapshot(payment))


async def billing_managers(session: AsyncSession) -> list[int]:
    """Who hears about overdue payments: superadmins and holders of payments.confirm."""
    rows = await session.scalars(
        select(User.id).where(User.is_active, User.is_superadmin).union(
            select(User.id)
            .join(UserRole, UserRole.user_id == User.id)
            .join(RolePermission, RolePermission.role_id == UserRole.role_id)
            .where(User.is_active, RolePermission.permission_code == "payments.confirm")
        )
    )
    return list(rows)


async def run_billing_jobs(session: AsyncSession, now: datetime | None = None) -> dict:
    """Mark overdue customers and send due-soon reminders (TZ 7). Idempotent."""
    now = now or utcnow()
    managers = await billing_managers(session)

    overdue = (
        await session.scalars(
            select(Customer)
            .where(
                Customer.archived_at.is_(None),
                Customer.subscription_status.in_(ACTIVE_BILLING),
                Customer.next_payment_at < now,
            )
            .with_for_update(skip_locked=True)
        )
    ).all()
    for c in overdue:
        before = snapshot(c)
        c.subscription_status = "overdue"
        record(session, actor_id=None, action="customer.overdue", entity=c, before=before, after=snapshot(c))
        due = c.next_payment_at.date().isoformat()
        recipients = set(managers)
        if c.attached_user_id:
            recipients.add(c.attached_user_id)
        await notify_many(
            session,
            recipients,
            type="payment.overdue",
            title=f"Просрочена оплата: {c.business_name}",
            body=f"Дата оплаты: {due}",
            params={"name": c.business_name, "date": due},
            entity_type="customer",
            entity_id=c.id,
            dedupe_key=f"overdue:{c.id}:{due}",
        )

    days = int(await get_value(session, "payment_reminder_days"))
    due_soon = (
        await session.scalars(
            select(Customer).where(
                Customer.archived_at.is_(None),
                Customer.subscription_status.in_(ACTIVE_BILLING),
                and_(Customer.next_payment_at >= now, Customer.next_payment_at <= now + timedelta(days=days)),
            )
        )
    ).all()
    reminded = 0
    for c in due_soon:
        recipients = {c.attached_user_id} if c.attached_user_id else set(managers)
        due = c.next_payment_at.date().isoformat()
        await notify_many(
            session,
            recipients,
            type="payment.due_soon",
            title=f"Скоро оплата: {c.business_name}",
            body=f"Дата оплаты: {due}",
            params={"name": c.business_name, "date": due},
            entity_type="customer",
            entity_id=c.id,
            dedupe_key=f"due_soon:{c.id}:{due}",
        )
        reminded += 1
    return {"overdue_marked": len(overdue), "reminders": reminded}
