from datetime import date
from decimal import Decimal

from sqlalchemy import Date, ForeignKey, Index, Integer, Numeric, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base, IdMixin, TimestampMixin


class Employee(IdMixin, TimestampMixin, Base):
    """A person on the payroll. May have a Cora login (user_id) or not (an installer, a cleaner…)."""

    __tablename__ = "hr_employees"

    full_name: Mapped[str] = mapped_column(String(200))
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), unique=True)
    phone: Mapped[str | None] = mapped_column(String(32))
    position: Mapped[str | None] = mapped_column(String(120))     # lavozim
    department: Mapped[str | None] = mapped_column(String(120))   # bo'lim
    employment: Mapped[str] = mapped_column(String(16), default="full")  # full | part | contract | intern
    status: Mapped[str] = mapped_column(String(16), default="working")   # working | vacation | sick | left
    hired_on: Mapped[date | None] = mapped_column(Date)
    left_on: Mapped[date | None] = mapped_column(Date)
    birth_date: Mapped[date | None] = mapped_column(Date)
    salary: Mapped[Decimal] = mapped_column(Numeric(14, 2), default=0)  # a month
    # % of the company's monthly profit on top of the salary (see hr.router._profit_base)
    profit_percent: Mapped[Decimal] = mapped_column(Numeric(5, 2), default=0, server_default="0")
    currency: Mapped[str] = mapped_column(String(3), default="TJS")
    pay_day: Mapped[int | None] = mapped_column(Integer)  # day of the month the salary is due
    passport: Mapped[str | None] = mapped_column(String(64))
    tax_id: Mapped[str | None] = mapped_column(String(32))
    card: Mapped[str | None] = mapped_column(String(32))
    address: Mapped[str | None] = mapped_column(String(300))
    emergency_contact: Mapped[str | None] = mapped_column(String(200))
    notes: Mapped[str | None] = mapped_column(Text)
    created_by_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))


class PayrollEntry(IdMixin, TimestampMixin, Base):
    """Money to or from a person for a month: salary paid, an advance, a bonus, a fine (deduction)."""

    __tablename__ = "payroll_entries"
    __table_args__ = (Index("ix_payroll_period", "period", "employee_id"),)

    employee_id: Mapped[int] = mapped_column(ForeignKey("hr_employees.id", ondelete="CASCADE"), index=True)
    period: Mapped[str] = mapped_column(String(7))  # "2026-12": the month it counts for
    kind: Mapped[str] = mapped_column(String(16))  # salary | advance | bonus | deduction
    amount: Mapped[Decimal] = mapped_column(Numeric(14, 2))
    currency: Mapped[str] = mapped_column(String(3))
    paid_on: Mapped[date] = mapped_column(Date)
    method: Mapped[str] = mapped_column(String(16), default="cash")
    note: Mapped[str | None] = mapped_column(Text)
    created_by_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))


class Absence(IdMixin, TimestampMixin, Base):
    """Days away: vacation, sick leave, unpaid leave, a business trip."""

    __tablename__ = "hr_absences"

    employee_id: Mapped[int] = mapped_column(ForeignKey("hr_employees.id", ondelete="CASCADE"), index=True)
    kind: Mapped[str] = mapped_column(String(16))  # vacation | sick | unpaid | trip | other
    starts_on: Mapped[date] = mapped_column(Date)
    ends_on: Mapped[date] = mapped_column(Date)
    note: Mapped[str | None] = mapped_column(Text)
    created_by_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
