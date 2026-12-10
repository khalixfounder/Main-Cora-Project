"""Expenses: where the money goes, in TJS, UZS and USD, by category.

Salaries, advances and bonuses paid in HR land here too (category "payroll"), so
the totals are what really left the till; those rows are changed from HR only.
"""

from datetime import date
from decimal import Decimal
from typing import Literal

from fastapi import APIRouter, Depends, File, Query, UploadFile
from pydantic import BaseModel, Field
from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.approval import owner_ok
from app.core.db import get_session, utcnow
from app.core.deps import Principal, require
from app.core.errors import BusinessRuleError, NotFound
from app.core.query import like
from app.core.schemas import ORMModel
from app.modules.audit.service import record, snapshot
from app.modules.chats.avatars import image_mime
from app.modules.expenses.models import Expense, ExpenseCategory
from app.modules.integrations import files

router = APIRouter(prefix="/expenses", tags=["expenses"])

Currency = Literal["TJS", "UZS", "USD"]
Method = Literal["cash", "card", "transfer"]
MAX_RECEIPT = 10 * 1024 * 1024


class CategoryIn(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    color: str | None = Field(default=None, max_length=16)
    position: int | None = None
    is_active: bool | None = None


class CategoryOut(ORMModel):
    id: int
    name: str
    code: str | None
    color: str | None
    position: int
    is_active: bool


class ExpenseIn(BaseModel):
    spent_on: date
    category_id: int | None = None
    amount: Decimal = Field(gt=0, max_digits=14, decimal_places=2)
    currency: Currency = "TJS"
    method: Method = "cash"
    payee: str | None = Field(default=None, max_length=200)
    note: str | None = Field(default=None, max_length=2000)
    account_id: int | None = None


class ExpenseUpdate(BaseModel):
    spent_on: date | None = None
    category_id: int | None = None
    amount: Decimal | None = Field(default=None, gt=0, max_digits=14, decimal_places=2)
    currency: Currency | None = None
    method: Method | None = None
    payee: str | None = Field(default=None, max_length=200)
    note: str | None = Field(default=None, max_length=2000)
    account_id: int | None = None


DEFAULT_CATEGORIES = [
    ("payroll", "Oylik va avanslar", "#5b3fd6"), (None, "Ijara", "#1d6fd1"), (None, "Kommunal xizmatlar", "#0891b2"),
    (None, "Internet va aloqa", "#0ea5e9"), (None, "Reklama va marketing", "#db2777"),
    (None, "Transport va yoqilg'i", "#ea580c"), (None, "Ofis va xo'jalik", "#65a30d"), (None, "Uskunalar", "#7c3aed"),
    (None, "Soliq va to'lovlar", "#dc2626"), (None, "Boshqa", "#64748b"),
]


async def ensure_categories(session: AsyncSession) -> None:
    """The starting categories on an empty table, and the salary one always."""
    if not await session.scalar(select(func.count()).select_from(ExpenseCategory)):
        for i, (code, name, color) in enumerate(DEFAULT_CATEGORIES):
            session.add(ExpenseCategory(code=code, name=name, color=color, position=i))
        await session.flush()
    elif not await session.scalar(select(ExpenseCategory.id).where(ExpenseCategory.code == "payroll")):
        session.add(ExpenseCategory(code="payroll", name=DEFAULT_CATEGORIES[0][1], color=DEFAULT_CATEGORIES[0][2], position=0))
        await session.flush()


def _out(e: Expense) -> dict:
    return {
        "id": e.id, "spent_on": e.spent_on, "category_id": e.category_id, "amount": f"{Decimal(e.amount):.2f}",
        "currency": e.currency, "method": e.method, "payee": e.payee, "note": e.note,
        "receipt": files.link(e.receipt_key) if e.receipt_key else None,
        "payroll": e.payroll_entry_id is not None, "account_id": e.account_id, "created_by_id": e.created_by_id, "created_at": e.created_at,
    }


def _money(totals: dict) -> dict[str, str]:
    return {c: f"{v:.2f}" for c, v in sorted(totals.items())}


# ---------------------------------------------------------------- categories


@router.get("/categories", response_model=list[CategoryOut])
async def list_categories(_: Principal = Depends(require("expenses.view")), session: AsyncSession = Depends(get_session)):
    await ensure_categories(session)
    await session.commit()
    return (await session.scalars(select(ExpenseCategory).order_by(ExpenseCategory.position, ExpenseCategory.id))).all()


@router.post("/categories", response_model=CategoryOut, status_code=201)
async def create_category(data: CategoryIn, principal: Principal = Depends(require("expenses.manage")),
                          session: AsyncSession = Depends(get_session),
                          _ok: None = Depends(owner_ok("expense.category.create"))):
    last = await session.scalar(select(func.max(ExpenseCategory.position))) or 0
    cat = ExpenseCategory(name=data.name.strip(), color=data.color, position=data.position if data.position is not None else last + 1,
                          is_active=True if data.is_active is None else data.is_active)
    session.add(cat)
    await session.flush()
    record(session, actor_id=principal.id, action="expense_category.create", entity=cat, after=snapshot(cat))
    await session.commit()
    return cat


@router.patch("/categories/{cat_id}", response_model=CategoryOut)
async def update_category(cat_id: int, data: CategoryIn, principal: Principal = Depends(require("expenses.manage")),
                          session: AsyncSession = Depends(get_session),
                          _ok: None = Depends(owner_ok("expense.category.update"))):
    cat = await session.get(ExpenseCategory, cat_id)
    if cat is None:
        raise NotFound("Category not found")
    before = snapshot(cat)
    for k, v in data.model_dump(exclude_unset=True).items():
        setattr(cat, k, v.strip() if isinstance(v, str) and k == "name" else v)
    record(session, actor_id=principal.id, action="expense_category.update", entity=cat, before=before, after=snapshot(cat))
    await session.commit()
    return cat


@router.delete("/categories/{cat_id}", status_code=204)
async def delete_category(cat_id: int, principal: Principal = Depends(require("expenses.manage")),
                          session: AsyncSession = Depends(get_session),
                          _ok: None = Depends(owner_ok("expense.category.delete"))):
    """Unused: deleted. Used by expenses: hidden from new ones, the old ones keep their category."""
    cat = await session.get(ExpenseCategory, cat_id)
    if cat is None:
        raise NotFound("Category not found")
    if cat.code == "payroll":
        raise BusinessRuleError("Salaries need this category", code="category_system")
    used = await session.scalar(select(func.count()).select_from(Expense).where(Expense.category_id == cat.id))
    record(session, actor_id=principal.id, action="expense_category.delete", entity=cat, before=snapshot(cat))
    if used:
        cat.is_active = False
    else:
        await session.delete(cat)
    await session.commit()


# ------------------------------------------------------------------ expenses


def _filters(date_from: date | None, date_to: date | None, category_id: int | None, currency: str | None,
             q: str | None) -> list:
    where = [Expense.deleted_at.is_(None)]
    if date_from:
        where.append(Expense.spent_on >= date_from)
    if date_to:
        where.append(Expense.spent_on <= date_to)
    if category_id:
        where.append(Expense.category_id == category_id)
    if currency:
        where.append(Expense.currency == currency)
    if q and q.strip():
        p = like(q.strip())
        where.append(or_(Expense.payee.ilike(p), Expense.note.ilike(p)))
    return where


@router.get("")
async def list_expenses(
    date_from: date | None = None,
    date_to: date | None = None,
    category_id: int | None = None,
    currency: Currency | None = None,
    q: str | None = Query(None, max_length=200),
    limit: int = Query(50, ge=1, le=500),
    offset: int = Query(0, ge=0),
    _: Principal = Depends(require("expenses.view")),
    session: AsyncSession = Depends(get_session),
) -> dict:
    where = _filters(date_from, date_to, category_id, currency, q)
    total = await session.scalar(select(func.count()).select_from(Expense).where(*where)) or 0
    rows = (await session.scalars(select(Expense).where(*where)
                                  .order_by(Expense.spent_on.desc(), Expense.id.desc()).limit(limit).offset(offset))).all()
    totals: dict[str, Decimal] = {}
    by_cat: dict[int | None, dict[str, Decimal]] = {}
    for cat_id, cur, amount in (await session.execute(
        select(Expense.category_id, Expense.currency, func.sum(Expense.amount)).where(*where)
        .group_by(Expense.category_id, Expense.currency)
    )).all():
        totals[cur] = totals.get(cur, Decimal(0)) + amount
        by_cat.setdefault(cat_id, {})[cur] = amount
    return {
        "items": [_out(e) for e in rows], "total": total, "limit": limit, "offset": offset,
        "totals": _money(totals),
        "by_category": [{"category_id": k, "totals": _money(v)} for k, v in by_cat.items()],
    }


@router.get("/trend")
async def expense_trend(
    months: int = Query(12, ge=1, le=36),
    category_id: int | None = None,
    _: Principal = Depends(require("expenses.view")),
    session: AsyncSession = Depends(get_session),
) -> dict:
    """Spending per month for the last `months` months, one series per currency."""
    today = utcnow().date()
    y, m = today.year, today.month
    keys: list[str] = []
    for i in range(months - 1, -1, -1):
        mm = m - i
        yy = y + (mm - 1) // 12
        mm = (mm - 1) % 12 + 1
        keys.append(f"{yy:04d}-{mm:02d}")
    start = date(int(keys[0][:4]), int(keys[0][5:]), 1)
    where = _filters(start, None, category_id, None, None)
    month = func.to_char(Expense.spent_on, "YYYY-MM")
    series: dict[str, list[str]] = {}
    for key, cur, amount in (await session.execute(
        select(month, Expense.currency, func.sum(Expense.amount)).where(*where).group_by(month, Expense.currency)
    )).all():
        if key not in keys:
            continue
        row = series.setdefault(cur, ["0.00"] * len(keys))
        row[keys.index(key)] = f"{Decimal(amount):.2f}"
    return {"months": keys, "series": dict(sorted(series.items()))}


async def _category(session: AsyncSession, cat_id: int | None) -> None:
    if cat_id is None:
        return
    cat = await session.get(ExpenseCategory, cat_id)
    if cat is None:
        raise NotFound("Category not found")
    if cat.code == "payroll":
        raise BusinessRuleError("Salaries are paid from HR", code="payroll_from_hr")


@router.post("", status_code=201)
async def create_expense(data: ExpenseIn, principal: Principal = Depends(require("expenses.manage")),
                         session: AsyncSession = Depends(get_session),
                         _ok: None = Depends(owner_ok("expense.create"))) -> dict:
    await _category(session, data.category_id)
    from app.modules.accounts.router import resolve_account

    e = Expense(**data.model_dump(exclude={"account_id"}), created_by_id=principal.id,
                account_id=await resolve_account(session, data.account_id))
    session.add(e)
    await session.flush()
    record(session, actor_id=principal.id, action="expense.create", entity=e, after=snapshot(e))
    await session.commit()
    return _out(e)


async def _editable(session: AsyncSession, exp_id: int) -> Expense:
    e = await session.get(Expense, exp_id)
    if e is None or e.deleted_at is not None:
        raise NotFound("Expense not found")
    if e.payroll_entry_id is not None:
        raise BusinessRuleError("Change salaries in HR", code="payroll_from_hr")
    return e


@router.patch("/{exp_id}")
async def update_expense(exp_id: int, data: ExpenseUpdate, principal: Principal = Depends(require("expenses.manage")),
                         session: AsyncSession = Depends(get_session),
                         _ok: None = Depends(owner_ok("expense.update"))) -> dict:
    e = await _editable(session, exp_id)
    changes = data.model_dump(exclude_unset=True)
    if "category_id" in changes:
        await _category(session, changes["category_id"])
    if changes.get("account_id"):
        from app.modules.accounts.router import resolve_account

        changes["account_id"] = await resolve_account(session, changes["account_id"])
    before = snapshot(e)
    for k, v in changes.items():
        if v is None and k in ("spent_on", "amount", "currency", "method"):
            continue
        setattr(e, k, v)
    record(session, actor_id=principal.id, action="expense.update", entity=e, before=before, after=snapshot(e))
    await session.commit()
    return _out(e)


@router.delete("/{exp_id}", status_code=204)
async def delete_expense(exp_id: int, principal: Principal = Depends(require("expenses.manage")),
                         session: AsyncSession = Depends(get_session), _ok: None = Depends(owner_ok("expense.delete"))):
    e = await _editable(session, exp_id)
    e.deleted_at = utcnow()
    record(session, actor_id=principal.id, action="expense.delete", entity=e, before=snapshot(e))
    await session.commit()


@router.put("/{exp_id}/receipt")
async def set_receipt(exp_id: int, file: UploadFile = File(...), principal: Principal = Depends(require("expenses.manage")),
                      session: AsyncSession = Depends(get_session)) -> dict:
    """A photo or PDF of the receipt."""
    e = await session.get(Expense, exp_id)
    if e is None or e.deleted_at is not None:
        raise NotFound("Expense not found")
    data = await file.read(MAX_RECEIPT + 1)
    if len(data) > MAX_RECEIPT:
        raise files.FileTooLarge("The file is larger than 10 MB")
    mime = image_mime(data) or ("application/pdf" if data[:5] == b"%PDF-" else None)
    if mime is None:
        raise BusinessRuleError("Send a photo (JPG, PNG, WebP) or a PDF", code="bad_receipt")
    stored = await files.save(session, data, conversation_id=f"expense:{e.id}", kind="photo" if mime.startswith("image/") else "document",
                              mime=mime, name=file.filename or "receipt", direction="receipt", created_by_id=principal.id)
    e.receipt_key = stored.key
    record(session, actor_id=principal.id, action="expense.receipt", entity=e)
    await session.commit()
    return _out(e)
