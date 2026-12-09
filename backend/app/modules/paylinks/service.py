"""Links a customer opens to pay a payment through Payme, Click or Uzum Bank (with a QR of the same link).

The merchant ids and keys are entered in Settings > Payment systems and kept in
`integration_accounts` (keys sealed, never returned). Each system pays only in
so'm, so links are made for UZS payments only.

- Payme: checkout.paycom.uz/<base64 of m=…;ac.<field>=<payment id>;a=<tiyin>>
- Click: my.click.uz/services/pay?service_id=…&merchant_id=…&amount=…&transaction_param=<payment id>
- Uzum Bank: the Checkout API registers an order and returns its page (POST /api/v1/payment/register)
"""

import base64
import time
from decimal import Decimal
from typing import Any

import httpx
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.customers.models import Payment
from app.modules.integrations import channels

# provider -> (config fields, secret fields)
GATEWAYS: dict[str, tuple[tuple[str, ...], tuple[str, ...]]] = {
    "payme": (("merchant_id", "account_field", "test"), ("key",)),
    "click": (("service_id", "merchant_id", "merchant_user_id"), ("secret_key",)),
    "uzum": (("terminal_id", "base_url"), ("api_key",)),
}
REQUIRED = {"payme": ("merchant_id",), "click": ("service_id", "merchant_id"), "uzum": ("terminal_id",)}
REQUIRED_SECRETS = {"payme": (), "click": (), "uzum": ("api_key",)}
UZUM_BASE = "https://checkout-key.inplat-tech.com"
TIMEOUT = httpx.Timeout(12.0, connect=5.0)
_uzum_cache: dict[tuple[int, str], tuple[float, str]] = {}


class LinkError(Exception):
    """The payment system refused; the message is safe to show."""


def tiyin(amount: Decimal) -> int:
    return int((Decimal(amount) * 100).quantize(Decimal("1")))


def payme_link(cfg: dict, payment: Payment, return_url: str | None = None) -> str:
    field = (cfg.get("account_field") or "order_id").strip()
    parts = [f"m={cfg['merchant_id']}", f"ac.{field}={payment.id}", f"a={tiyin(payment.amount)}", "l=uz"]
    if return_url:
        parts.append(f"c={return_url}")
    code = base64.b64encode(";".join(parts).encode()).decode()
    base = "https://test.paycom.uz" if cfg.get("test") else "https://checkout.paycom.uz"
    return f"{base}/{code}"


def click_link(cfg: dict, payment: Payment, return_url: str | None = None) -> str:
    from urllib.parse import urlencode

    q = {"service_id": cfg["service_id"], "merchant_id": cfg["merchant_id"],
         "amount": f"{Decimal(payment.amount):.2f}", "transaction_param": str(payment.id)}
    if cfg.get("merchant_user_id"):
        q["merchant_user_id"] = cfg["merchant_user_id"]
    if return_url:
        q["return_url"] = return_url
    return "https://my.click.uz/services/pay?" + urlencode(q)


async def uzum_link(cfg: dict, keys: dict, payment: Payment, customer_name: str) -> str:
    cache_key = (payment.id, f"{payment.amount}")
    hit = _uzum_cache.get(cache_key)
    if hit and hit[0] > time.time():
        return hit[1]
    base = (cfg.get("base_url") or UZUM_BASE).rstrip("/")
    body: dict[str, Any] = {
        "amount": tiyin(payment.amount), "clientId": str(payment.customer_id), "currency": 860,
        "paymentDetails": f"CORA: {customer_name} #{payment.id}"[:120], "orderNumber": f"cora-{payment.id}",
        "viewType": "REDIRECT", "sessionTimeoutSecs": 1800, "paymentParams": {"payType": "ONE_STEP"},
    }
    try:
        async with httpx.AsyncClient(timeout=TIMEOUT) as client:
            r = await client.post(f"{base}/api/v1/payment/register", json=body, headers={
                "X-Terminal-Id": str(cfg["terminal_id"]), "X-API-Key": keys["api_key"], "Content-Language": "uz-UZ"})
    except httpx.HTTPError as exc:
        raise LinkError("Uzum Bank javob bermadi") from exc
    try:
        data = r.json()
    except ValueError:
        data = {}
    url = ((data.get("result") or {}).get("paymentRedirectUrl")) if isinstance(data, dict) else None
    if r.status_code >= 400 or not url:
        msg = (data.get("message") if isinstance(data, dict) else None) or f"HTTP {r.status_code}"
        raise LinkError(f"Uzum Bank: {str(msg)[:160]}")
    _uzum_cache[cache_key] = (time.time() + 25 * 60, url)
    return url


async def configured(session: AsyncSession) -> dict[str, tuple[dict, dict]]:
    """Gateways switched on and filled in: provider -> (config, keys)."""
    out: dict[str, tuple[dict, dict]] = {}
    for p in GATEWAYS:
        acc = await channels.account(session, p)
        cfg, keys = acc.config or {}, channels.keys(acc)
        if acc.enabled and all(cfg.get(k) for k in REQUIRED[p]) and all(keys.get(k) for k in REQUIRED_SECRETS[p]):
            out[p] = (cfg, keys)
    return out


async def links_for(session: AsyncSession, payment: Payment, customer_name: str) -> list[dict]:
    out: list[dict] = []
    for p, (cfg, keys) in (await configured(session)).items():
        try:
            if p == "payme":
                url = payme_link(cfg, payment)
            elif p == "click":
                url = click_link(cfg, payment)
            else:
                url = await uzum_link(cfg, keys, payment, customer_name)
            out.append({"provider": p, "url": url})
        except LinkError as exc:
            out.append({"provider": p, "url": None, "error": str(exc)})
    order = {"payme": 0, "click": 1, "uzum": 2}
    return sorted(out, key=lambda x: order.get(x["provider"], 9))
