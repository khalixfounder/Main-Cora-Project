from datetime import datetime
from decimal import Decimal
from typing import Annotated, Literal

from pydantic import BaseModel, EmailStr, Field

from app.core.schemas import ORMModel

CustomerStatus = Literal["new", "active", "suspended", "blocked"]
SubscriptionStatus = Literal["trial", "active", "overdue", "blocked"]
Provider = Literal["manual", "card", "bitopay", "atmos", "payme", "click", "uzum"]
Currency = Literal["TJS", "UZS", "USD"]
Prices = dict[Currency, Annotated[Decimal, Field(ge=0)]]


# ------------------------------------------------------------------ tariffs


class TariffIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    product: str | None = None
    months: int = Field(default=1, ge=0, le=60)
    bonus_months: int = Field(default=0, ge=0, le=60)
    price: Decimal = Field(default=Decimal(0), ge=0)
    currency: Currency = "TJS"
    prices: Prices = {}
    is_trial: bool = False
    trial_days: int | None = Field(default=None, ge=1, le=365)
    is_active: bool = True
    position: int = 0


class TariffUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=120)
    product: str | None = None
    months: int | None = Field(default=None, ge=0, le=60)
    bonus_months: int | None = Field(default=None, ge=0, le=60)
    price: Decimal | None = Field(default=None, ge=0)
    currency: Currency | None = None
    prices: Prices | None = None
    is_trial: bool | None = None
    trial_days: int | None = Field(default=None, ge=1, le=365)
    is_active: bool | None = None
    position: int | None = None


class TariffOut(ORMModel):
    id: int
    name: str
    product: str | None
    months: int
    bonus_months: int = 0
    price: Decimal
    currency: str
    prices: dict = {}
    is_trial: bool
    trial_days: int | None
    is_active: bool
    position: int


# ---------------------------------------------------------------- customers


class CustomerBase(BaseModel):
    owner_name: str | None = Field(default=None, max_length=200)
    phone: str | None = Field(default=None, max_length=32)
    email: EmailStr | None = None
    region: str | None = Field(default=None, max_length=80)
    address: str | None = Field(default=None, max_length=300)
    business_type: str | None = Field(default=None, max_length=80)
    product: str | None = Field(default=None, max_length=32)
    tariff_id: int | None = None
    currency: Currency | None = None
    attached_partner_id: int | None = None
    attached_until: datetime | None = None
    notes: str | None = None
    tg_id: int | None = None
    bito_id: str | None = Field(default=None, max_length=64)
    amo_id: int | None = None
    extra: dict | None = None
    installed_at: datetime | None = None
    installed_by_id: int | None = None
    devices_count: int | None = Field(default=None, ge=0, le=10000)
    users_count: int | None = Field(default=None, ge=0, le=10000)
    branches_count: int | None = Field(default=None, ge=0, le=10000)


# What the customer paid for the installation itself: asked every time (0 is a valid answer).
InstallFee = Annotated[Decimal, Field(ge=0, le=Decimal("999999999999"), max_digits=14, decimal_places=2)]
PaymentKind = Literal["subscription", "installation"]


class CustomerCreate(CustomerBase):
    business_name: str = Field(min_length=1, max_length=200)
    install_fee: InstallFee | None = None
    install_fee_currency: Currency | None = None
    install_fee_provider: Provider | None = None
    install_fee_account_id: int | None = None
    attached_user_id: int | None = Field(default=None, description="Bo'sh bo'lsa, yaratgan xodim")
    status: CustomerStatus = "new"
    # Set both for a customer who already pays (e.g. moved from another system);
    # otherwise the customer starts a free trial.
    next_payment_at: datetime | None = None
    subscription_status: SubscriptionStatus | None = None


class CustomerUpdate(CustomerBase):
    business_name: str | None = Field(default=None, min_length=1, max_length=200)
    attached_user_id: int | None = None
    status: CustomerStatus | None = None
    subscription_status: SubscriptionStatus | None = None
    next_payment_at: datetime | None = None


class CustomerOut(ORMModel):
    id: int
    business_name: str
    owner_name: str | None
    phone: str | None
    email: str | None
    region: str | None
    address: str | None
    business_type: str | None
    product: str | None
    tariff_id: int | None
    currency: str
    attached_user_id: int | None
    attached_partner_id: int | None
    attached_until: datetime | None
    status: str
    subscription_status: str
    next_payment_at: datetime | None
    blocked_at: datetime | None
    notes: str | None
    tg_id: int | None
    bito_id: str | None
    amo_id: int | None
    installed_at: datetime | None
    installed_by_id: int | None
    devices_count: int | None
    users_count: int | None = None
    branches_count: int | None
    archived_at: datetime | None
    created_at: datetime
    updated_at: datetime
    extra: dict
    install_fee: Decimal | None = None
    install_fee_currency: str | None = None


class DebtorOut(BaseModel):
    customer: CustomerOut
    days_overdue: int
    expected_amount: Decimal | None
    currency: str | None
    tariff_name: str | None = None
    # Last confirmed payment: {"amount", "currency", "paid_at"}.
    last_payment: dict | None = None
    # Payments waiting for confirmation: {"count", "amount", "currency"}.
    pending: dict | None = None


class SubscriptionOut(ORMModel):
    id: int
    customer_id: int
    tariff_id: int | None
    payment_id: int | None
    starts_at: datetime
    ends_at: datetime
    months: int
    bonus_months: int = 0
    amount: Decimal
    currency: str
    is_trial: bool


# ----------------------------------------------------------------- payments


class PaymentCreate(BaseModel):
    amount: Decimal = Field(gt=0)
    currency: Currency | None = None
    provider: Provider = "manual"
    tariff_id: int | None = Field(default=None, description="Bo'sh bo'lsa, mijozning tarifi")
    months: int | None = Field(default=None, ge=1, le=60, description="Bo'sh bo'lsa, tarif muddati")
    bonus_months: int | None = Field(default=None, ge=0, le=36,
                                    description="Tekin qo'shiladigan oylar; bo'sh bo'lsa, tarifdagi bonus")
    paid_at: datetime | None = None
    payment_url: str | None = Field(default=None, max_length=500)
    external_id: str | None = Field(default=None, max_length=100)
    note: str | None = None
    confirm: bool = Field(default=False, description="Darhol tasdiqlash (payments.confirm kerak)")
    kind: PaymentKind = "subscription"
    account_id: int | None = Field(default=None, description="Qaysi karta/kassaga tushdi; bo'sh bo'lsa, asosiy karta")


class PaymentOut(ORMModel):
    id: int
    customer_id: int
    tariff_id: int | None
    months: int | None
    bonus_months: int = 0
    amount: Decimal
    currency: str
    provider: str
    status: str
    payment_url: str | None
    external_id: str | None
    paid_at: datetime | None
    confirmed_by_id: int | None
    confirmed_at: datetime | None
    note: str | None
    created_by_id: int | None
    created_at: datetime
    kind: str = "subscription"
    account_id: int | None = None
    receipt: str | None = None
    customer_name: str | None = None


class BlockIn(BaseModel):
    reason: str | None = None


class PaymentCancelIn(BaseModel):
    reason: str | None = None


class InstallFeeIn(BaseModel):
    amount: InstallFee
    currency: Currency
    provider: Provider | None = None
    account_id: int | None = None


class ContractOut(ORMModel):
    id: int
    customer_id: int
    number: str | None
    signed_at: datetime | None
    amount: Decimal | None
    currency: str | None
    services: list
    notes: str | None
    file_name: str | None
    file_size: int | None
    file_mime: str | None
    created_by_id: int | None
    created_at: datetime
