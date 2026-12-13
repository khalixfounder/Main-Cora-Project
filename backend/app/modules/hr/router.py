"""HR: the people on the payroll, what they earn, what they got, and the days they are away.

Money in a month, per person:
  due = salary + profit share + bonuses − deductions (fines) − advances − salary already paid
  profit share = profit_percent % of the month's company profit (if above zero), where
  profit = confirmed payments − expenses (salary payouts left out) − the month's fixed salaries
Advances and salary payments leave the till, so each one is also an expense
(category "payroll"); bonuses and fines only change what is due.
"""

import calendar
import re
from datetime import date
from decimal import Decimal
from typing import Literal

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.approval import owner_ok
from app.core.db import get_session
from app.core.deps import Principal, require
from app.core.errors import BusinessRuleError, Conflict, NotFound
from app.core.query import like
from app.modules.audit.service import record, snapshot
from app.modules.auth.models import User
from app.modules.expenses.models import Expense, ExpenseCategory
from app.modules.hr.models import Absence, Employee, PayrollEntry

router = APIRouter(prefix="/hr", tags=["hr"])

Currency = Literal["TJS", "UZS", "USD"]
Method = Literal["cash", "card", "transfer"]
EntryKind = Literal["salary", "advance", "bonus", "deduction"]
CASH_KINDS = ("salary", "advance")  # these leave the till
PERIOD_RE = re.compile(r"^\d{4}-(0[1-9]|1[0-2])$")
KIND_NOTE = {"salary": "Oylik", "advance": "Avans"}


class EmployeeIn(BaseModel):
    full_name: str = Field(min_length=1, max_length=200)
    user_id: int | None = None
    phone: str | None = Field(default=None, max_length=32)
    position: str | None = Field(default=None, max_length=120)
    department: str | None = Field(default=None, max_length=120)
    employment: Literal["full", "part", "contract", "intern"] = "full"
    status: Literal["working", "vacation", "sick", "left"] = "working"
    hired_on: date | None = None
    left_on: date | None = None
    birth_date: date | None = None
    salary: Decimal = Field(default=Decimal(0), ge=0, max_digits=14, decimal_places=2)
    profit_percent: Decimal = Field(default=Decimal(0), ge=0, le=100, max_digits=5, decimal_places=2)
    currency: Currency = "TJS"
    pay_day: int | None = Field(default=None, ge=1, le=31)
    passport: str | None = Field(default=None, max_length=64)
    tax_id: str | None = Field(default=None, max_length=32)
    card: str | None = Field(default=None, max_length=32)
    address: str | None = Field(default=None, max_length=300)
    emergency_contact: str | None = Field(default=None, max_length=200)
    notes: str | None = Field(default=None, max_length=4000)


class EmployeeUpdate(EmployeeIn):
    full_name: str | None = Field(default=None, min_length=1, max_length=200)  # type: ignore[assignment]
    employment: Literal["full", "part", "contract", "intern"] | None = None  # type: ignore[assignment]
    status: Literal["working", "vacation", "sick", "left"] | None = None  # type: ignore[assignment]
    salary: Decimal | None = Field(default=None, ge=0, max_digits=14, decimal_places=2)  # type: ignore[assignment]
    profit_percent: Decimal | None = Field(default=None, ge=0, le=100, max_digits=5, decimal_places=2)  # type: ignore[assignment]
    currency: Currency | None = None  # type: ignore[assignment]


def _valid_period(v: str) -> str:
    if not PERIOD_RE.match(v):
        raise ValueError("period is YYYY-MM")
    return v


class EntryIn(BaseModel):
    kind: EntryKind
    period: str
    amount: Decimal = Field(gt=0, max_digits=14, decimal_places=2)
    paid_on: date | None = None
    method: Method = "cash"
    note: str | None = Field(default=None, max_length=1000)
    account_id: int | None = None

    _period = field_validator("period")(classmethod(lambda cls, v: _valid_period(v)))


class PayIn(BaseModel):
    employee_id: int
    period: str
    method: Method = "cash"
    paid_on: date | None = None
    account_id: int | None = None

    _period = field_validator("period")(classmethod(lambda cls, v: _valid_period(v)))


class AbsenceIn(BaseModel):
    kind: Literal["vacation", "sick", "unpaid", "trip", "other"]
    starts_on: date
    ends_on: date
    note: str | None = Field(default=None, max_length=1000)


def _emp_out(e: Employee, away: Absence | None = None) -> dict:
    return {
        "id": e.id, "full_name": e.full_name, "user_id": e.user_id, "phone": e.phone, "position": e.position,
        "department": e.department, "employment": e.employment, "status": e.status, "hired_on": e.hired_on,
        "left_on": e.left_on, "birth_date": e.birth_date, "salary": f"{Decimal(e.salary):.2f}",
        "profit_percent": f"{Decimal(e.profit_percent or 0):.2f}", "currency": e.currency,
        "pay_day": e.pay_day, "passport": e.passport, "tax_id": e.tax_id, "card": e.card, "address": e.address,
        "emergency_contact": e.emergency_contact, "notes": e.notes, "created_at": e.created_at,
        "away": {"kind": away.kind, "until": away.ends_on} if away else None,
    }


def _entry_out(x: PayrollEntry) -> dict:
    return {"id": x.id, "employee_id": x.employee_id, "period": x.period, "kind": x.kind, "amount": f"{Decimal(x.amount):.2f}",
            "currency": x.currency, "paid_on": x.paid_on, "method": x.method, "note": x.note,
            "created_by_id": x.created_by_id, "created_at": x.created_at}


def _abs_out(a: Absence) -> dict:
    return {"id": a.id, "employee_id": a.employee_id, "kind": a.kind, "starts_on": a.starts_on, "ends_on": a.ends_on,
            "note": a.note, "days": (a.ends_on - a.starts_on).days + 1}


async def _away_now(session: AsyncSession, ids: list[int]) -> dict[int, Absence]:
    if not ids:
        return {}
    today = date.today()
    rows = await session.scalars(select(Absence).where(
        Absence.employee_id.in_(ids), Absence.starts_on <= today, Absence.ends_on >= today))
    return {a.employee_id: a for a in rows}


async def _employee(session: AsyncSession, emp_id: int) -> Employee:
    e = await session.get(Employee, emp_id)
    if e is None:
        raise NotFound("Employee not found")
    return e


async def _check_user(session: AsyncSession, user_id: int | None, exclude: int | None = None) -> None:
    if user_id is None:
        return
    if await session.get(User, user_id) is None:
        raise NotFound("User not found")
    taken = await session.scalar(select(Employee.id).where(Employee.user_id == user_id, Employee.id != (exclude or 0)))
    if taken:
        raise Conflict("This login already has an HR card", code="hr_user_taken")


# ----------------------------------------------------------------- employees


@router.get("/employees")
async def list_employees(
    q: str | None = Query(None, max_length=200),
    include_left: bool = False,
    _: Principal = Depends(require("hr.view")),
    session: AsyncSession = Depends(get_session),
) -> dict:
    where = [] if include_left else [Employee.status != "left"]
    if q and q.strip():
        p = like(q.strip())
        where.append(or_(Employee.full_name.ilike(p), Employee.phone.ilike(p), Employee.position.ilike(p),
                         Employee.department.ilike(p)))
    rows = (await session.scalars(select(Employee).where(*where).order_by(Employee.full_name))).all()
    away = await _away_now(session, [e.id for e in rows])
    payroll: dict[str, Decimal] = {}
    for e in rows:
        if e.status != "left":
            payroll[e.currency] = payroll.get(e.currency, Decimal(0)) + e.salary
    return {"items": [_emp_out(e, away=away.get(e.id)) for e in rows], "total": len(rows),
            "payroll": {c: f"{v:.2f}" for c, v in sorted(payroll.items())}}


@router.post("/employees", status_code=201)
async def create_employee(data: EmployeeIn, principal: Principal = Depends(require("hr.manage")),
                          session: AsyncSession = Depends(get_session),
                          _ok: None = Depends(owner_ok("hr.employee.create"))) -> dict:
    await _check_user(session, data.user_id)
    e = Employee(**data.model_dump(), created_by_id=principal.id)
    session.add(e)
    await session.flush()
    record(session, actor_id=principal.id, action="hr.employee.create", entity=e, after=snapshot(e))
    await session.commit()
    return _emp_out(e)


@router.post("/employees/import-users")
async def import_users(principal: Principal = Depends(require("hr.manage")),
                       session: AsyncSession = Depends(get_session)) -> dict:
    """An HR card for every active Cora user who has none yet (name, phone, region kept in sync later by hand)."""
    have = select(Employee.user_id).where(Employee.user_id.is_not(None))
    users = (await session.scalars(select(User).where(User.is_active.is_(True), User.id.not_in(have)))).all()
    for u in users:
        session.add(Employee(full_name=u.full_name, user_id=u.id, phone=u.phone, created_by_id=principal.id))
    if users:
        record(session, actor_id=principal.id, action="hr.employee.import", entity_type="hr", entity_id="import",
               meta={"count": len(users)})
    await session.commit()
    return {"added": len(users)}


@router.get("/employees/{emp_id}")
async def get_employee(emp_id: int, _: Principal = Depends(require("hr.view")),
                       session: AsyncSession = Depends(get_session)) -> dict:
    e = await _employee(session, emp_id)
    entries = (await session.scalars(select(PayrollEntry).where(PayrollEntry.employee_id == e.id)
                                     .order_by(PayrollEntry.paid_on.desc(), PayrollEntry.id.desc()).limit(500))).all()
    absences = (await session.scalars(select(Absence).where(Absence.employee_id == e.id)
                                      .order_by(Absence.starts_on.desc()).limit(200))).all()
    away = await _away_now(session, [e.id])
    return {**_emp_out(e, away=away.get(e.id)), "entries": [_entry_out(x) for x in entries],
            "absences": [_abs_out(a) for a in absences]}


@router.patch("/employees/{emp_id}")
async def update_employee(emp_id: int, data: EmployeeUpdate, principal: Principal = Depends(require("hr.manage")),
                          session: AsyncSession = Depends(get_session),
                          _ok: None = Depends(owner_ok("hr.employee.update"))) -> dict:
    e = await _employee(session, emp_id)
    changes = data.model_dump(exclude_unset=True)
    if "user_id" in changes:
        await _check_user(session, changes["user_id"], exclude=e.id)
    before = snapshot(e)
    for k, v in changes.items():
        if v is None and k in ("full_name", "employment", "status", "salary", "profit_percent", "currency"):
            continue
        setattr(e, k, v)
    if changes.get("status") == "left" and e.left_on is None:
        e.left_on = date.today()
    record(session, actor_id=principal.id, action="hr.employee.update", entity=e, before=before, after=snapshot(e))
    await session.commit()
    return _emp_out(e)


@router.delete("/employees/{emp_id}", status_code=204)
async def delete_employee(emp_id: int, principal: Principal = Depends(require("hr.manage")),
                          session: AsyncSession = Depends(get_session),
                          _ok: None = Depends(owner_ok("hr.employee.delete"))):
    """Only a card with no money history; someone who was paid is marked as left instead."""
    e = await _employee(session, emp_id)
    if await session.scalar(select(func.count()).select_from(PayrollEntry).where(PayrollEntry.employee_id == e.id)):
        raise BusinessRuleError("This person has payroll history: mark them as left", code="hr_has_history")
    record(session, actor_id=principal.id, action="hr.employee.delete", entity=e, before=snapshot(e))
    await session.delete(e)
    await session.commit()


# ------------------------------------------------------------------- payroll


async def _payroll_category(session: AsyncSession) -> int | None:
    from app.modules.expenses.router import ensure_categories

    await ensure_categories(session)
    return await session.scalar(select(ExpenseCategory.id).where(ExpenseCategory.code == "payroll"))


async def _add_entry(session: AsyncSession, principal: Principal, e: Employee, kind: str, period: str,
                     amount: Decimal, paid_on: date, method: str, note: str | None,
                     account_id: int | None = None) -> PayrollEntry:
    x = PayrollEntry(employee_id=e.id, period=period, kind=kind, amount=amount, currency=e.currency,
                     paid_on=paid_on, method=method, note=note, created_by_id=principal.id)
    session.add(x)
    await session.flush()
    if kind in CASH_KINDS:
        from app.modules.accounts.router import resolve_account

        session.add(Expense(
            account_id=await resolve_account(session, account_id),
            spent_on=paid_on, category_id=await _payroll_category(session), amount=amount, currency=e.currency,
            method=method, payee=e.full_name, note=f"{KIND_NOTE[kind]} · {period}" + (f" · {note}" if note else ""),
            payroll_entry_id=x.id, created_by_id=principal.id))
    record(session, actor_id=principal.id, action=f"hr.{kind}", entity=x, after=snapshot(x))
    return x


@router.post("/employees/{emp_id}/entries", status_code=201)
async def add_entry(emp_id: int, data: EntryIn, principal: Principal = Depends(require("hr.manage")),
                    session: AsyncSession = Depends(get_session),
                    _ok: None = Depends(owner_ok("hr.entry.create"))) -> dict:
    e = await _employee(session, emp_id)
    x = await _add_entry(session, principal, e, data.kind, data.period, data.amount, data.paid_on or date.today(),
                         data.method, data.note, data.account_id)
    await session.commit()
    return _entry_out(x)


@router.delete("/entries/{entry_id}", status_code=204)
async def delete_entry(entry_id: int, principal: Principal = Depends(require("hr.manage")),
                       session: AsyncSession = Depends(get_session), _ok: None = Depends(owner_ok("hr.entry.delete"))):
    """A mistaken entry: removed together with its expense."""
    x = await session.get(PayrollEntry, entry_id)
    if x is None:
        raise NotFound("Entry not found")
    record(session, actor_id=principal.id, action="hr.entry.delete", entity=x, before=snapshot(x))
    await session.delete(x)
    await session.commit()


def _bounds(period: str) -> tuple[date, date]:
    y, m = map(int, period.split("-"))
    return date(y, m, 1), date(y, m, calendar.monthrange(y, m)[1])


async def _profit_base(session: AsyncSession, period: str, fixed: dict[str, Decimal]) -> dict[str, Decimal]:
    """The month's profit per currency that a profit share is counted from.

    Salary payouts (expenses tied to a payroll entry) are left out, otherwise paying the share would
    shrink the profit it is counted from; the fixed salaries of the month are taken off instead."""
    from zoneinfo import ZoneInfo

    from app.core.config import get_settings
    from app.core.dates import month_bounds
    from app.modules.customers.models import Payment
    from app.modules.expenses.models import Expense

    y, m = map(int, period.split("-"))
    start, end = month_bounds(y, m, ZoneInfo(get_settings().timezone))
    first, last = _bounds(period)
    out: dict[str, Decimal] = {}
    for cur, amount in (await session.execute(
        select(Payment.currency, func.sum(Payment.amount))
        .where(Payment.status == "confirmed", Payment.paid_at >= start, Payment.paid_at < end).group_by(Payment.currency)
    )).all():
        out[cur] = out.get(cur, Decimal(0)) + Decimal(amount or 0)
    for cur, amount in (await session.execute(
        select(Expense.currency, func.sum(Expense.amount))
        .where(Expense.deleted_at.is_(None), Expense.payroll_entry_id.is_(None),
               Expense.spent_on >= first, Expense.spent_on <= last).group_by(Expense.currency)
    )).all():
        out[cur] = out.get(cur, Decimal(0)) - Decimal(amount or 0)
    for cur, amount in fixed.items():
        out[cur] = out.get(cur, Decimal(0)) - amount
    return out


async def _sheet(session: AsyncSession, period: str) -> list[dict]:
    start, end = _bounds(period)
    people = (await session.scalars(select(Employee).where(
        or_(Employee.hired_on.is_(None), Employee.hired_on <= end),
        or_(Employee.status != "left", Employee.left_on >= start),
    ).order_by(Employee.full_name))).all()
    sums: dict[tuple[int, str], Decimal] = {}
    for emp_id, kind, amount in (await session.execute(
        select(PayrollEntry.employee_id, PayrollEntry.kind, func.sum(PayrollEntry.amount))
        .where(PayrollEntry.period == period).group_by(PayrollEntry.employee_id, PayrollEntry.kind)
    )).all():
        sums[(emp_id, kind)] = amount
    days_away: dict[int, int] = {}
    for a in await session.scalars(select(Absence).where(Absence.starts_on <= end, Absence.ends_on >= start)):
        d = (min(a.ends_on, end) - max(a.starts_on, start)).days + 1
        days_away[a.employee_id] = days_away.get(a.employee_id, 0) + d
    fixed: dict[str, Decimal] = {}
    for e in people:
        fixed[e.currency] = fixed.get(e.currency, Decimal(0)) + Decimal(e.salary)
    profit = await _profit_base(session, period, fixed) if any(e.profit_percent for e in people) else {}
    rows = []
    for e in people:
        get = lambda k: sums.get((e.id, k), Decimal(0))  # noqa: E731
        pct = Decimal(e.profit_percent or 0)
        base = profit.get(e.currency, Decimal(0))
        share = (max(base, Decimal(0)) * pct / 100).quantize(Decimal("0.01")) if pct else Decimal(0)
        due = e.salary + share + get("bonus") - get("deduction") - get("advance") - get("salary")
        rows.append({
            "employee_id": e.id, "full_name": e.full_name, "position": e.position, "currency": e.currency,
            "salary": str(e.salary), "profit_percent": f"{pct:.2f}", "profit_base": f"{base:.2f}",
            "profit_share": f"{share:.2f}", "bonus": str(get("bonus")), "deduction": str(get("deduction")),
            "advance": str(get("advance")), "paid": str(get("salary")), "due": str(due),
            "days_away": days_away.get(e.id, 0), "pay_day": e.pay_day, "status": e.status,
        })
    return rows


@router.get("/payroll")
async def payroll(period: str = Query(..., pattern=r"^\d{4}-(0[1-9]|1[0-2])$"),
                  _: Principal = Depends(require("hr.view")), session: AsyncSession = Depends(get_session)) -> dict:
    rows = await _sheet(session, period)
    totals: dict[str, dict[str, Decimal]] = {}
    for r in rows:
        t = totals.setdefault(r["currency"], {k: Decimal(0) for k in ("salary", "profit_share", "bonus", "deduction", "advance", "paid", "due")})
        for k in t:
            t[k] += Decimal(r[k])
    return {"period": period, "rows": rows,
            "totals": {c: {k: f"{v:.2f}" for k, v in t.items()} for c, t in sorted(totals.items())}}


@router.get("/entries")
async def list_entries(period: str = Query(..., pattern=r"^\d{4}-(0[1-9]|1[0-2])$"), currency: str | None = None,
                       _: Principal = Depends(require("hr.view")), session: AsyncSession = Depends(get_session)) -> list[dict]:
    """Every advance, bonus, fine and payout of a month (the payroll card opens this), newest first."""
    stmt = select(PayrollEntry, Employee.full_name).join(Employee, Employee.id == PayrollEntry.employee_id) \
        .where(PayrollEntry.period == period)
    if currency:
        stmt = stmt.where(PayrollEntry.currency == currency)
    rows = (await session.execute(stmt.order_by(PayrollEntry.paid_on.desc(), PayrollEntry.id.desc()))).all()
    return [{**_entry_out(x), "full_name": name} for x, name in rows]


@router.post("/payroll/pay", status_code=201)
async def pay_salary(data: PayIn, principal: Principal = Depends(require("hr.manage")),
                     session: AsyncSession = Depends(get_session),
                     _ok: None = Depends(owner_ok("hr.payroll.pay"))) -> dict:
    """Pay what is still due for the month, in one go."""
    e = await _employee(session, data.employee_id)
    row = next((r for r in await _sheet(session, data.period) if r["employee_id"] == e.id), None)
    due = Decimal(row["due"]) if row else Decimal(0)
    if due <= 0:
        raise BusinessRuleError("Nothing is due for this month", code="hr_nothing_due")
    x = await _add_entry(session, principal, e, "salary", data.period, due, data.paid_on or date.today(), data.method, None,
                         data.account_id)
    await session.commit()
    return _entry_out(x)


# ------------------------------------------------------------------ absences


@router.get("/absences")
async def list_absences(date_from: date | None = None, date_to: date | None = None,
                        _: Principal = Depends(require("hr.view")), session: AsyncSession = Depends(get_session)) -> dict:
    where = []
    if date_from:
        where.append(Absence.ends_on >= date_from)
    if date_to:
        where.append(Absence.starts_on <= date_to)
    rows = (await session.scalars(select(Absence).where(*where).order_by(Absence.starts_on.desc()).limit(500))).all()
    return {"items": [_abs_out(a) for a in rows]}


@router.post("/employees/{emp_id}/absences", status_code=201)
async def add_absence(emp_id: int, data: AbsenceIn, principal: Principal = Depends(require("hr.manage")),
                      session: AsyncSession = Depends(get_session)) -> dict:
    e = await _employee(session, emp_id)
    if data.ends_on < data.starts_on:
        raise BusinessRuleError("The last day is before the first", code="hr_bad_dates")
    a = Absence(employee_id=e.id, **data.model_dump(), created_by_id=principal.id)
    session.add(a)
    await session.flush()
    record(session, actor_id=principal.id, action="hr.absence.create", entity=a, after=snapshot(a))
    await session.commit()
    return _abs_out(a)


@router.delete("/absences/{absence_id}", status_code=204)
async def delete_absence(absence_id: int, principal: Principal = Depends(require("hr.manage")),
                         session: AsyncSession = Depends(get_session)):
    a = await session.get(Absence, absence_id)
    if a is None:
        raise NotFound("Absence not found")
    record(session, actor_id=principal.id, action="hr.absence.delete", entity=a, before=snapshot(a))
    await session.delete(a)
    await session.commit()
