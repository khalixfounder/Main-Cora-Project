from datetime import datetime
from decimal import Decimal

from sqlalchemy import BigInteger, Boolean, DateTime, ForeignKey, Index, Integer, Numeric, String, Text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base, IdMixin, TimestampMixin, utcnow

CUSTOMER_STATUSES = ("new", "active", "suspended", "blocked")
SUBSCRIPTION_STATUSES = ("trial", "active", "overdue", "blocked")
PAYMENT_PROVIDERS = ("manual", "card", "bitopay", "atmos", "payme", "click", "uzum")
PAYMENT_STATUSES = ("pending", "confirmed", "cancelled")


CURRENCIES = ("TJS", "UZS", "USD")


class Tariff(IdMixin, TimestampMixin, Base):
    """Tariff table (1 / 3 / 6 / 12 months, free trial) managed from settings."""

    __tablename__ = "tariffs"

    name: Mapped[str] = mapped_column(String(120))
    product: Mapped[str | None] = mapped_column(String(32))
    months: Mapped[int] = mapped_column(Integer, default=1)
    # Free months on top: pay `months`, use `months + bonus_months`.
    bonus_months: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    price: Mapped[Decimal] = mapped_column(Numeric(14, 2), default=0)
    currency: Mapped[str] = mapped_column(String(3), default="TJS")
    # Price per currency, e.g. {"TJS": "300", "UZS": "350000", "USD": "28"}; `price` is the fallback.
    prices: Mapped[dict] = mapped_column(JSONB, default=dict)
    is_trial: Mapped[bool] = mapped_column(Boolean, default=False)
    trial_days: Mapped[int | None] = mapped_column(Integer)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    position: Mapped[int] = mapped_column(Integer, default=0)
    # Deleted from settings but still named in old subscriptions and payments: hidden everywhere else.
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class Customer(IdMixin, TimestampMixin, Base):
    __tablename__ = "customers"
    __table_args__ = (
        Index(
            "ix_customers_business_name_trgm", "business_name",
            postgresql_using="gin", postgresql_ops={"business_name": "gin_trgm_ops"},
        ),
        Index("ix_customers_phone_trgm", "phone", postgresql_using="gin", postgresql_ops={"phone": "gin_trgm_ops"}),
        Index("ix_customers_billing", "subscription_status", "next_payment_at"),
    )

    business_name: Mapped[str] = mapped_column(String(200))
    owner_name: Mapped[str | None] = mapped_column(String(200))
    phone: Mapped[str | None] = mapped_column(String(32))
    email: Mapped[str | None] = mapped_column(String(254))
    region: Mapped[str | None] = mapped_column(String(80), index=True)
    address: Mapped[str | None] = mapped_column(String(300))
    business_type: Mapped[str | None] = mapped_column(String(80))
    product: Mapped[str | None] = mapped_column(String(32))
    tariff_id: Mapped[int | None] = mapped_column(ForeignKey("tariffs.id", ondelete="SET NULL"))
    # Currency the customer pays in (TJS, UZS, USD); follows the last confirmed payment.
    currency: Mapped[str] = mapped_column(String(3), default="TJS")

    # Installation of Bito ERP / POS at this business ("ustanovka").
    installed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    installed_by_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    devices_count: Mapped[int | None] = mapped_column(Integer)
    users_count: Mapped[int | None] = mapped_column(Integer)  # staff accounts in Bito; above the plan's count costs extra
    branches_count: Mapped[int | None] = mapped_column(Integer)

    attached_user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), index=True)
    # M4 partners module comes later; kept as a plain id until then.
    attached_partner_id: Mapped[int | None] = mapped_column(BigInteger)
    attached_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    status: Mapped[str] = mapped_column(String(16), default="new")
    subscription_status: Mapped[str] = mapped_column(String(16), default="trial")
    next_payment_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    blocked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    notes: Mapped[str | None] = mapped_column(Text)

    # External ids live in their own columns (TZ 6).
    tg_id: Mapped[int | None] = mapped_column(BigInteger, unique=True)
    bito_id: Mapped[str | None] = mapped_column(String(64), unique=True)
    amo_id: Mapped[int | None] = mapped_column(BigInteger, unique=True)

    created_by_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    archived_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # What the customer paid for the installation itself (separate from the subscription).
    # None = not asked (old records); 0 = asked and nothing was paid.
    install_fee: Mapped[Decimal | None] = mapped_column(Numeric(14, 2))
    install_fee_currency: Mapped[str | None] = mapped_column(String(3))
    extra: Mapped[dict] = mapped_column(JSONB, default=dict)


class Subscription(IdMixin, Base):
    """One paid (or trial) period of a customer."""

    __tablename__ = "subscriptions"

    customer_id: Mapped[int] = mapped_column(ForeignKey("customers.id", ondelete="CASCADE"), index=True)
    tariff_id: Mapped[int | None] = mapped_column(ForeignKey("tariffs.id", ondelete="SET NULL"))
    payment_id: Mapped[int | None] = mapped_column(ForeignKey("payments.id", ondelete="SET NULL"))
    starts_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    ends_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    months: Mapped[int] = mapped_column(Integer, default=0)
    bonus_months: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    amount: Mapped[Decimal] = mapped_column(Numeric(14, 2), default=0)
    currency: Mapped[str] = mapped_column(String(3), default="TJS")
    is_trial: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class Payment(IdMixin, TimestampMixin, Base):
    __tablename__ = "payments"
    __table_args__ = (Index("ix_payments_status_paid", "status", "paid_at"),)

    customer_id: Mapped[int] = mapped_column(ForeignKey("customers.id", ondelete="CASCADE"), index=True)
    tariff_id: Mapped[int | None] = mapped_column(ForeignKey("tariffs.id", ondelete="SET NULL"))
    months: Mapped[int | None] = mapped_column(Integer)
    bonus_months: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    amount: Mapped[Decimal] = mapped_column(Numeric(14, 2))
    currency: Mapped[str] = mapped_column(String(3), default="TJS")
    provider: Mapped[str] = mapped_column(String(16), default="manual")
    status: Mapped[str] = mapped_column(String(16), default="pending")
    payment_url: Mapped[str | None] = mapped_column(String(500))
    external_id: Mapped[str | None] = mapped_column(String(100))
    paid_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    confirmed_by_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    confirmed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    note: Mapped[str | None] = mapped_column(Text)
    created_by_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    # "subscription" extends the paid period; "installation" is the one-off setup fee and never does.
    kind: Mapped[str] = mapped_column(String(16), default="subscription", server_default="subscription")
    # the company card or cash desk the money went to (the primary one when nobody chose)
    account_id: Mapped[int | None] = mapped_column(ForeignKey("payment_accounts.id", ondelete="SET NULL"), index=True)
    # the photo or PDF of the receipt (bot_files key); every hand-entered payment should carry one
    receipt_key: Mapped[str | None] = mapped_column(String(64))

    @property
    def receipt(self) -> str | None:
        from app.modules.integrations import files

        return files.link(self.receipt_key) if self.receipt_key else None


class CustomerContract(IdMixin, Base):
    """The two-party agreement for an installation: number, date, agreed sum, services, signed file."""

    __tablename__ = "customer_contracts"

    customer_id: Mapped[int] = mapped_column(ForeignKey("customers.id", ondelete="CASCADE"), index=True)
    number: Mapped[str | None] = mapped_column(String(64))
    signed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    amount: Mapped[Decimal | None] = mapped_column(Numeric(14, 2))
    currency: Mapped[str | None] = mapped_column(String(3))
    services: Mapped[list] = mapped_column(JSONB, default=list)
    notes: Mapped[str | None] = mapped_column(Text)
    file_name: Mapped[str | None] = mapped_column(String(200))
    file_path: Mapped[str | None] = mapped_column(String(300))
    file_size: Mapped[int | None] = mapped_column(Integer)
    file_mime: Mapped[str | None] = mapped_column(String(100))
    created_by_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class PaymentDraft(IdMixin, Base):
    """A payment a staff member is telling the bot about, filled in over a few messages
    (receipt photo, who paid, for what, how much) until it can be booked."""

    __tablename__ = "payment_drafts"

    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    text: Mapped[str | None] = mapped_column(Text)
    receipt_key: Mapped[str | None] = mapped_column(String(64))
    customer_id: Mapped[int | None] = mapped_column(ForeignKey("customers.id", ondelete="CASCADE"))
    kind: Mapped[str | None] = mapped_column(String(16))  # subscription | installation
    months: Mapped[int | None] = mapped_column(Integer)
    amount: Mapped[Decimal | None] = mapped_column(Numeric(14, 2))
    currency: Mapped[str | None] = mapped_column(String(3))
    candidates: Mapped[list | None] = mapped_column(JSONB)
    payment_id: Mapped[int | None] = mapped_column(ForeignKey("payments.id", ondelete="SET NULL"))
    state: Mapped[str] = mapped_column(String(16), default="open")  # open | done | dropped
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)
