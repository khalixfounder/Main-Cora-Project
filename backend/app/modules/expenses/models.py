from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import Boolean, Date, DateTime, ForeignKey, Index, Integer, Numeric, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base, IdMixin, TimestampMixin


class ExpenseCategory(IdMixin, TimestampMixin, Base):
    """What money goes on: rent, advertising, transport… Salaries have their own system category."""

    __tablename__ = "expense_categories"

    name: Mapped[str] = mapped_column(String(80))
    # "payroll" for the one HR writes salaries into; None for the owner's own categories.
    code: Mapped[str | None] = mapped_column(String(32), unique=True)
    color: Mapped[str | None] = mapped_column(String(16))
    position: Mapped[int] = mapped_column(Integer, default=0)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)


class Expense(IdMixin, TimestampMixin, Base):
    __tablename__ = "expenses"
    __table_args__ = (Index("ix_expenses_spent", "spent_on", "currency"),)

    spent_on: Mapped[date] = mapped_column(Date)
    category_id: Mapped[int | None] = mapped_column(ForeignKey("expense_categories.id", ondelete="SET NULL"), index=True)
    amount: Mapped[Decimal] = mapped_column(Numeric(14, 2))
    currency: Mapped[str] = mapped_column(String(3), default="TJS")
    method: Mapped[str] = mapped_column(String(16), default="cash")  # cash | card | transfer
    account_id: Mapped[int | None] = mapped_column(ForeignKey("payment_accounts.id", ondelete="SET NULL"), index=True)
    payee: Mapped[str | None] = mapped_column(String(200))
    note: Mapped[str | None] = mapped_column(Text)
    receipt_key: Mapped[str | None] = mapped_column(String(32))  # a stored file (bot_files)
    # Written by HR for a salary, an advance or a bonus: removed together with that entry.
    payroll_entry_id: Mapped[int | None] = mapped_column(ForeignKey("payroll_entries.id", ondelete="CASCADE"), unique=True)
    created_by_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
