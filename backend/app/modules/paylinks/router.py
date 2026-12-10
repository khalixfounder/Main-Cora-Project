"""Payment systems (Payme, Click, Uzum Bank): their settings and the pay links of a payment."""

from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.approval import owner_ok
from app.core.db import get_session
from app.core.deps import Principal, require
from app.core.errors import AppError, NotFound
from app.modules.accounts.models import PaymentAccount
from app.modules.audit.service import record
from app.modules.customers import service as customers
from app.modules.customers.models import Customer, Payment
from app.modules.integrations import channels
from app.modules.paylinks.service import GATEWAYS, REQUIRED, REQUIRED_SECRETS, links_for

router = APIRouter(tags=["paylinks"])


class BadConfig(AppError):
    status_code = 422
    code = "invalid_config"


class GatewayIn(BaseModel):
    enabled: bool | None = None
    config: dict | None = None
    secrets: dict[str, str | None] | None = None  # "" keeps, null clears; never returned


def _view(provider: str, acc) -> dict:
    cfg_fields, secret_fields = GATEWAYS[provider]
    have = channels.keys(acc)
    return {"provider": provider, "enabled": acc.enabled,
            "config": {k: (acc.config or {}).get(k) for k in cfg_fields},
            "secrets_set": {k: bool(have.get(k)) for k in secret_fields}}


@router.get("/paylinks/gateways")
async def list_gateways(_: Principal = Depends(require("settings.manage")),
                        session: AsyncSession = Depends(get_session)) -> list[dict]:
    out = [_view(p, await channels.account(session, p)) for p in GATEWAYS]
    await session.commit()
    return out


@router.put("/paylinks/gateways/{provider}")
async def save_gateway(provider: str, data: GatewayIn, principal: Principal = Depends(require("settings.manage")),
                       session: AsyncSession = Depends(get_session),
                       _ok: None = Depends(owner_ok("gateway.update"))) -> dict:
    if provider not in GATEWAYS:
        raise NotFound("Unknown payment system")
    cfg_fields, secret_fields = GATEWAYS[provider]
    acc = await channels.account(session, provider, lock=True)
    changed: list[str] = []
    if data.config is not None:
        cfg = dict(acc.config or {})
        for k, v in data.config.items():
            if k not in cfg_fields:
                raise BadConfig(f"Unknown field: {k}", details={"field": k})
            if v in (None, ""):
                cfg.pop(k, None)
            elif k == "test":
                cfg[k] = bool(v)
            else:
                cfg[k] = str(v).strip()[:200]
            changed.append(f"config.{k}")
        acc.config = cfg
    if data.secrets:
        if set(data.secrets) - set(secret_fields):
            raise BadConfig("Unknown key")
        channels.set_keys(acc, data.secrets)
        changed += [f"secret.{k}" for k, v in data.secrets.items() if v is None or (v or "").strip()]
    if data.enabled is not None:
        acc.enabled = data.enabled
        changed.append("enabled")
    if acc.enabled:
        have = channels.keys(acc)
        missing = [k for k in REQUIRED[provider] if not (acc.config or {}).get(k)]
        missing += [k for k in REQUIRED_SECRETS[provider] if not have.get(k)]
        if missing:
            raise BadConfig("Fill in the fields before switching on", code="missing_keys", details={"fields": missing})
    acc.updated_by_id = principal.id
    record(session, actor_id=principal.id, action="integration.update", entity_type="integration",
           entity_id=provider, meta={"changed": changed, "enabled": acc.enabled})
    await session.commit()
    return _view(provider, acc)


@router.get("/payments/{payment_id}/pay-links")
async def pay_links(payment_id: int, principal: Principal = Depends(require("payments.view")),
                    session: AsyncSession = Depends(get_session)) -> dict:
    """Everything a customer needs to pay this payment: gateway links (UZS only) and the primary card."""
    payment = await session.get(Payment, payment_id)
    if payment is None:
        raise NotFound("Payment not found", code="payment_not_found")
    customer: Customer = await customers.get_customer_scoped(session, principal, payment.customer_id, "payments.view")
    links = await links_for(session, payment, customer.business_name) if payment.currency == "UZS" else []
    acc = await session.scalar(select(PaymentAccount).where(PaymentAccount.is_primary.is_(True),
                                                            PaymentAccount.is_active.is_(True)).limit(1))
    card = ({"name": acc.name, "card_number": acc.card_number, "holder": acc.holder, "bank": acc.bank,
             "kind": acc.kind, "currency": acc.currency, "color": acc.color} if acc else None)
    gateways_on = bool(links) or bool(await _any_on(session))
    return {"payment_id": payment.id, "amount": f"{payment.amount:.2f}", "currency": payment.currency,
            "status": payment.status, "customer": customer.business_name, "links": links, "card": card,
            "uzs_only": payment.currency != "UZS" and gateways_on}


async def _any_on(session: AsyncSession) -> bool:
    for p in GATEWAYS:
        if (await channels.account(session, p)).enabled:
            return True
    return False
