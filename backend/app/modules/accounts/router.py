"""Company cards, cash desks and bank accounts: balances per currency, every movement, transfers.

Money in = confirmed customer payments booked to the account; money out = expenses
(salaries and advances from HR included); transfers move money between our own
accounts. Anything booked without an account goes to the primary one.
"""

from datetime import date, datetime
from decimal import Decimal
from typing import Literal

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import func, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.approval import owner_ok
from app.core.db import get_session, utcnow
from app.core.deps import Principal, get_principal, require
from app.core.errors import BusinessRuleError, NotFound
from app.modules.accounts.models import AccountTransfer, PaymentAccount
from app.modules.audit.service import record, snapshot
from app.modules.customers.models import Customer, Payment
from app.modules.expenses.models import Expense, ExpenseCategory

router = APIRouter(prefix="/accounts", tags=["accounts"])

Kind = Literal["card", "cash", "bank", "wallet"]
Currency = Literal["TJS", "UZS", "USD"]


# ------------------------------------------------------------------ booking helpers (used by payments, expenses, HR)


async def resolve_account(session: AsyncSession, account_id: int | None) -> int | None:
    """The account a movement is booked to: the one chosen, else the primary one, else none."""
    if account_id:
        acc = await session.get(PaymentAccount, account_id)
        if not acc or not acc.is_active:
            raise BusinessRuleError("This account does not exist or is closed", code="account_invalid")
        return acc.id
    return await session.scalar(
        select(PaymentAccount.id).where(PaymentAccount.is_primary.is_(True), PaymentAccount.is_active.is_(True)).limit(1)
    )


# ------------------------------------------------------------------ schemas


def _digits(v: str | None) -> str | None:
    if v is None:
        return None
    d = "".join(ch for ch in v if ch.isdigit())
    return d or None


class AccountIn(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    kind: Kind = "card"
    card_number: str | None = Field(default=None, max_length=40)
    holder: str | None = Field(default=None, max_length=120)
    bank: str | None = Field(default=None, max_length=80)
    currency: Currency = "TJS"
    opening_balance: Decimal = Field(default=Decimal(0), max_digits=14, decimal_places=2)
    color: str | None = Field(default=None, max_length=16)
    note: str | None = Field(default=None, max_length=1000)
    is_primary: bool = False

    _num = field_validator("card_number")(classmethod(lambda cls, v: _digits(v)))


class AccountPatch(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=80)
    kind: Kind | None = None
    card_number: str | None = Field(default=None, max_length=40)
    holder: str | None = Field(default=None, max_length=120)
    bank: str | None = Field(default=None, max_length=80)
    currency: Currency | None = None
    opening_balance: Decimal | None = Field(default=None, max_digits=14, decimal_places=2)
    color: str | None = Field(default=None, max_length=16)
    note: str | None = Field(default=None, max_length=1000)
    is_active: bool | None = None

    _num = field_validator("card_number")(classmethod(lambda cls, v: _digits(v)))


class TransferIn(BaseModel):
    from_account_id: int
    to_account_id: int
    amount: Decimal = Field(gt=0, max_digits=14, decimal_places=2)
    currency: Currency
    moved_on: date | None = None
    note: str | None = Field(default=None, max_length=1000)


def _m(v: Decimal | int | None) -> str:
    return f"{Decimal(v or 0):.2f}"


# ------------------------------------------------------------------ balances


async def _sums(session: AsyncSession, since: datetime | None = None) -> dict[int, dict[str, dict[str, Decimal]]]:
    """{account: {currency: {"in": x, "out": y}}}, all time or since a moment."""
    out: dict[int, dict[str, dict[str, Decimal]]] = {}

    def add(acc: int, cur: str, side: str, v: Decimal) -> None:
        cell = out.setdefault(acc, {}).setdefault(cur, {"in": Decimal(0), "out": Decimal(0)})
        cell[side] += Decimal(v or 0)

    paid_at = func.coalesce(Payment.paid_at, Payment.confirmed_at, Payment.created_at)
    q = select(Payment.account_id, Payment.currency, func.sum(Payment.amount)).where(
        Payment.account_id.is_not(None), Payment.status == "confirmed")
    if since:
        q = q.where(paid_at >= since)
    for acc, cur, v in (await session.execute(q.group_by(Payment.account_id, Payment.currency))).all():
        add(acc, cur, "in", v)
    q = select(Expense.account_id, Expense.currency, func.sum(Expense.amount)).where(
        Expense.account_id.is_not(None), Expense.deleted_at.is_(None))
    if since:
        q = q.where(Expense.spent_on >= since.date())
    for acc, cur, v in (await session.execute(q.group_by(Expense.account_id, Expense.currency))).all():
        add(acc, cur, "out", v)
    q = select(AccountTransfer)
    if since:
        q = q.where(AccountTransfer.moved_on >= since.date())
    for t in (await session.scalars(q)).all():
        add(t.to_account_id, t.currency, "in", t.amount)
        add(t.from_account_id, t.currency, "out", t.amount)
    return out


def _balance(acc: PaymentAccount, sums: dict[str, dict[str, Decimal]]) -> dict[str, str]:
    bal: dict[str, Decimal] = {}
    if Decimal(acc.opening_balance or 0):
        bal[acc.currency] = Decimal(acc.opening_balance)
    for cur, x in sums.items():
        bal[cur] = bal.get(cur, Decimal(0)) + x["in"] - x["out"]
    if acc.currency not in bal:
        bal[acc.currency] = Decimal(0)
    return {c: _m(v) for c, v in sorted(bal.items(), key=lambda kv: (kv[0] != acc.currency, kv[0]))}


def _out(acc: PaymentAccount, all_time: dict, month: dict) -> dict:
    return {
        "id": acc.id, "name": acc.name, "kind": acc.kind, "card_number": acc.card_number, "holder": acc.holder,
        "bank": acc.bank, "currency": acc.currency, "opening_balance": _m(acc.opening_balance), "color": acc.color,
        "is_primary": acc.is_primary, "is_active": acc.is_active, "note": acc.note,
        "balance": _balance(acc, all_time.get(acc.id, {})),
        "month_in": {c: _m(x["in"]) for c, x in sorted(month.get(acc.id, {}).items()) if x["in"]},
        "month_out": {c: _m(x["out"]) for c, x in sorted(month.get(acc.id, {}).items()) if x["out"]},
    }


def _month_start() -> datetime:
    now = utcnow()
    return now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)


async def _get(session: AsyncSession, acc_id: int) -> PaymentAccount:
    acc = await session.get(PaymentAccount, acc_id)
    if not acc:
        raise NotFound("Account not found")
    return acc


async def _set_primary(session: AsyncSession, acc: PaymentAccount) -> None:
    await session.execute(update(PaymentAccount).where(PaymentAccount.id != acc.id).values(is_primary=False))
    acc.is_primary = True


# ------------------------------------------------------------------ routes


@router.get("")
async def list_accounts(include_closed: bool = False, _: Principal = Depends(require("accounts.view")),
                        session: AsyncSession = Depends(get_session)) -> dict:
    q = select(PaymentAccount).order_by(PaymentAccount.is_primary.desc(), PaymentAccount.position, PaymentAccount.id)
    if not include_closed:
        q = q.where(PaymentAccount.is_active.is_(True))
    rows = (await session.scalars(q)).all()
    all_time, month = await _sums(session), await _sums(session, _month_start())
    items = [_out(a, all_time, month) for a in rows]
    total: dict[str, Decimal] = {}
    for it in items:
        for cur, v in it["balance"].items():
            total[cur] = total.get(cur, Decimal(0)) + Decimal(v)
    unassigned = {
        "payments": await session.scalar(select(func.count()).select_from(Payment).where(
            Payment.account_id.is_(None), Payment.status == "confirmed")) or 0,
        "expenses": await session.scalar(select(func.count()).select_from(Expense).where(
            Expense.account_id.is_(None), Expense.deleted_at.is_(None))) or 0,
    }
    return {"items": items, "total": {c: _m(v) for c, v in sorted(total.items())}, "unassigned": unassigned}


@router.get("/requisites")
async def requisites(_: Principal = Depends(get_principal), session: AsyncSession = Depends(get_session)) -> dict:
    """The primary card, to show or send to a customer; anyone signed in may read it."""
    acc = await session.scalar(select(PaymentAccount).where(PaymentAccount.is_primary.is_(True),
                                                            PaymentAccount.is_active.is_(True)).limit(1))
    if not acc:
        return {"account": None}
    return {"account": {"id": acc.id, "name": acc.name, "kind": acc.kind, "card_number": acc.card_number,
                        "holder": acc.holder, "bank": acc.bank, "currency": acc.currency, "color": acc.color}}


@router.post("", status_code=201)
async def create_account(data: AccountIn, principal: Principal = Depends(require("accounts.manage")),
                         session: AsyncSession = Depends(get_session),
                         _ok: None = Depends(owner_ok("account.create"))) -> dict:
    acc = PaymentAccount(**data.model_dump(exclude={"is_primary"}), created_by_id=principal.id)
    session.add(acc)
    await session.flush()
    has_primary = await session.scalar(select(func.count()).select_from(PaymentAccount).where(
        PaymentAccount.is_primary.is_(True), PaymentAccount.id != acc.id))
    if data.is_primary or not has_primary:
        await _set_primary(session, acc)
    record(session, actor_id=principal.id, action="account.create", entity=acc, after=snapshot(acc))
    await session.commit()
    return _out(acc, {}, {})


@router.patch("/{acc_id}")
async def update_account(acc_id: int, data: AccountPatch, principal: Principal = Depends(require("accounts.manage")),
                         session: AsyncSession = Depends(get_session),
                         _ok: None = Depends(owner_ok("account.update"))) -> dict:
    acc = await _get(session, acc_id)
    before = snapshot(acc)
    for k, v in data.model_dump(exclude_unset=True).items():
        setattr(acc, k, v)
    if data.is_active is False:
        acc.is_primary = False
    record(session, actor_id=principal.id, action="account.update", entity=acc, before=before, after=snapshot(acc))
    await session.commit()
    return _out(acc, await _sums(session), await _sums(session, _month_start()))


@router.post("/{acc_id}/primary")
async def make_primary(acc_id: int, principal: Principal = Depends(require("accounts.manage")),
                       session: AsyncSession = Depends(get_session),
                       _ok: None = Depends(owner_ok("account.primary"))) -> dict:
    acc = await _get(session, acc_id)
    if not acc.is_active:
        raise BusinessRuleError("A closed account cannot be primary", code="account_invalid")
    await _set_primary(session, acc)
    record(session, actor_id=principal.id, action="account.primary", entity=acc)
    await session.commit()
    return {"ok": True}


@router.post("/{acc_id}/attach-unassigned")
async def attach_unassigned(acc_id: int, principal: Principal = Depends(require("accounts.manage")),
                            session: AsyncSession = Depends(get_session),
                            _ok: None = Depends(owner_ok("account.attach"))) -> dict:
    """Book every payment and expense that has no account yet to this one."""
    acc = await _get(session, acc_id)
    p = await session.execute(update(Payment).where(Payment.account_id.is_(None)).values(account_id=acc.id))
    e = await session.execute(update(Expense).where(Expense.account_id.is_(None)).values(account_id=acc.id))
    record(session, actor_id=principal.id, action="account.attach", entity=acc,
           meta={"payments": p.rowcount, "expenses": e.rowcount})
    await session.commit()
    return {"payments": p.rowcount, "expenses": e.rowcount}


@router.delete("/{acc_id}", status_code=204)
async def delete_account(acc_id: int, principal: Principal = Depends(require("accounts.manage")),
                         session: AsyncSession = Depends(get_session), _ok: None = Depends(owner_ok("account.delete"))) -> None:
    """An account with movements is closed (kept for history); an empty one is removed."""
    acc = await _get(session, acc_id)
    used = (await session.scalar(select(func.count()).select_from(Payment).where(Payment.account_id == acc.id)) or 0) \
        + (await session.scalar(select(func.count()).select_from(Expense).where(Expense.account_id == acc.id)) or 0) \
        + (await session.scalar(select(func.count()).select_from(AccountTransfer).where(
            or_(AccountTransfer.from_account_id == acc.id, AccountTransfer.to_account_id == acc.id))) or 0)
    record(session, actor_id=principal.id, action="account.delete", entity=acc, before=snapshot(acc))
    if used:
        acc.is_active, acc.is_primary = False, False
    else:
        await session.delete(acc)
    await session.commit()


@router.get("/{acc_id}/ledger")
async def ledger(acc_id: int, currency: Currency | None = None, limit: int = Query(200, ge=1, le=1000),
                 _: Principal = Depends(require("accounts.view")), session: AsyncSession = Depends(get_session)) -> dict:
    """Every movement of one account, newest first, with the balance after each (per currency)."""
    acc = await _get(session, acc_id)
    rows: list[dict] = []
    pq = (select(Payment, Customer.business_name).join(Customer, Customer.id == Payment.customer_id)
          .where(Payment.account_id == acc.id, Payment.status == "confirmed"))
    for p, name in (await session.execute(pq)).all():
        at = p.paid_at or p.confirmed_at or p.created_at
        rows.append({"type": "payment", "id": p.id, "date": at.date().isoformat(), "at": at.isoformat(),
                     "amount": _m(p.amount), "currency": p.currency, "sign": 1, "title": name,
                     "sub": p.kind, "customer_id": p.customer_id})
    eq = (select(Expense, ExpenseCategory.name, ExpenseCategory.code, ExpenseCategory.color)
          .outerjoin(ExpenseCategory, ExpenseCategory.id == Expense.category_id)
          .where(Expense.account_id == acc.id, Expense.deleted_at.is_(None)))
    for e, cname, ccode, ccolor in (await session.execute(eq)).all():
        rows.append({"type": "expense", "id": e.id, "date": e.spent_on.isoformat(),
                     "at": datetime.combine(e.spent_on, datetime.min.time()).isoformat() + f".{e.id:06d}",
                     "amount": _m(e.amount), "currency": e.currency, "sign": -1, "title": e.payee or cname or "",
                     "sub": cname, "category_code": ccode, "color": ccolor, "payroll": e.payroll_entry_id is not None})
    tq = select(AccountTransfer).where(or_(AccountTransfer.from_account_id == acc.id, AccountTransfer.to_account_id == acc.id))
    names = dict((await session.execute(select(PaymentAccount.id, PaymentAccount.name))).all())
    for t in (await session.scalars(tq)).all():
        incoming = t.to_account_id == acc.id
        other = t.from_account_id if incoming else t.to_account_id
        rows.append({"type": "transfer", "id": t.id, "date": t.moved_on.isoformat(),
                     "at": datetime.combine(t.moved_on, datetime.min.time()).isoformat() + f".{t.id:06d}",
                     "amount": _m(t.amount), "currency": t.currency, "sign": 1 if incoming else -1,
                     "title": names.get(other, ""), "sub": t.note, "other_id": other})
    if currency:
        rows = [r for r in rows if r["currency"] == currency]
    rows.sort(key=lambda r: (r["date"], r["at"]), reverse=True)
    # the balance after each movement, walking back from today's balance
    bal = {c: Decimal(v) for c, v in _balance(acc, (await _sums(session)).get(acc.id, {})).items()}
    for r in rows:
        r["balance_after"] = _m(bal.get(r["currency"], Decimal(0)))
        bal[r["currency"]] = bal.get(r["currency"], Decimal(0)) - r["sign"] * Decimal(r["amount"])
        r.pop("at")
    return {"items": rows[:limit], "total": len(rows)}


@router.post("/transfers", status_code=201)
async def create_transfer(data: TransferIn, principal: Principal = Depends(require("accounts.manage")),
                          session: AsyncSession = Depends(get_session),
                          _ok: None = Depends(owner_ok("transfer.create"))) -> dict:
    if data.from_account_id == data.to_account_id:
        raise BusinessRuleError("Pick two different accounts", code="transfer_same")
    for i in (data.from_account_id, data.to_account_id):
        acc = await session.get(PaymentAccount, i)
        if not acc or not acc.is_active:
            raise BusinessRuleError("This account does not exist or is closed", code="account_invalid")
    t = AccountTransfer(**data.model_dump(exclude={"moved_on"}), moved_on=data.moved_on or utcnow().date(),
                        created_by_id=principal.id)
    session.add(t)
    await session.flush()
    record(session, actor_id=principal.id, action="account.transfer", entity_type="account_transfer", entity_id=t.id,
           meta={"from": t.from_account_id, "to": t.to_account_id, "amount": _m(t.amount), "currency": t.currency})
    await session.commit()
    return {"id": t.id}


@router.delete("/transfers/{transfer_id}", status_code=204)
async def delete_transfer(transfer_id: int, principal: Principal = Depends(require("accounts.manage")),
                          session: AsyncSession = Depends(get_session), _ok: None = Depends(owner_ok("transfer.delete"))) -> None:
    t = await session.get(AccountTransfer, transfer_id)
    if not t:
        raise NotFound("Transfer not found")
    record(session, actor_id=principal.id, action="account.transfer_delete", entity_type="account_transfer",
           entity_id=t.id, meta={"amount": _m(t.amount), "currency": t.currency})
    await session.delete(t)
    await session.commit()
