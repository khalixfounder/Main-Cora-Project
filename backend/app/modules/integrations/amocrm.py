"""amoCRM -> Cora: every new amoCRM lead becomes a Cora lead (one way).

amoCRM calls our webhook (Settings > Webhooks in amoCRM) with a form body such as
`leads[add][0][id]=123&leads[add][0][name]=...`. amoCRM does not sign webhooks, so
the URL carries a long random token and the request must name our account's domain.
With a long-lived access token we read the lead's contact (name, phone, email).
"""

import re
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.crm.models import Lead
from app.modules.integrations import channels
from app.modules.integrations.channels import ChannelError
from app.modules.integrations.models import IntegrationAccount

DOMAIN_RE = re.compile(r"^[a-z0-9][a-z0-9-]{0,62}\.(amocrm\.ru|amocrm\.com|kommo\.com)$")
KEY_RE = re.compile(r"\[([^\]]*)\]")
MAX_LEADS = 50


def clean_domain(value: Any) -> str | None:
    """`https://Acme.amocrm.ru/leads` -> `acme.amocrm.ru`; anything else is refused (no requests to other hosts)."""
    if not value:
        return None
    text = str(value).strip().lower()
    text = re.sub(r"^https?://", "", text).split("/")[0]
    return text if DOMAIN_RE.match(text) else None


def parse_form(items: list[tuple[str, str]]) -> dict:
    """`leads[add][0][id]` style keys -> nested dicts (lists stay dicts keyed by index)."""
    out: dict = {}
    for raw_key, value in items:
        head = raw_key.split("[", 1)[0]
        parts = [head, *KEY_RE.findall(raw_key)]
        node = out
        for p in parts[:-1]:
            nxt = node.get(p)
            if not isinstance(nxt, dict):
                nxt = node[p] = {}
            node = nxt
        node[parts[-1]] = value
    return out


def _items(node: Any) -> list[dict]:
    if not isinstance(node, dict):
        return []
    return [v for _, v in sorted(node.items(), key=lambda kv: int(kv[0]) if str(kv[0]).isdigit() else 0)
            if isinstance(v, dict)][:MAX_LEADS]


def _field(contact: dict, code: str) -> str | None:
    for f in contact.get("custom_fields_values") or []:
        if isinstance(f, dict) and f.get("field_code") == code:
            for v in f.get("values") or []:
                if isinstance(v, dict) and v.get("value"):
                    return str(v["value"])
    return None


async def _api(acc: IntegrationAccount, path: str, params: dict | None = None) -> dict:
    domain = clean_domain((acc.config or {}).get("domain"))
    token = channels.keys(acc).get("access_token")
    if not domain or not token:
        raise ChannelError("amoCRM domain or access token is not set")
    return await channels.get_json(f"https://{domain}{path}", params=params,
                                   headers={"Authorization": f"Bearer {token}"})


async def check(acc: IntegrationAccount) -> dict:
    data = await _api(acc, "/api/v4/account")
    return {"ok": True, "account": data.get("name"), "id": data.get("id")}


async def _details(acc: IntegrationAccount, lead_id: int) -> dict:
    """Name, price and the main contact of an amoCRM lead (empty when no token)."""
    if not channels.keys(acc).get("access_token"):
        return {}
    lead = await _api(acc, f"/api/v4/leads/{lead_id}", {"with": "contacts"})
    out = {"name": lead.get("name"), "price": lead.get("price"), "pipeline_id": lead.get("pipeline_id"),
           "status_id": lead.get("status_id")}
    contacts = ((lead.get("_embedded") or {}).get("contacts")) or []
    main = next((c for c in contacts if isinstance(c, dict) and c.get("is_main")), contacts[0] if contacts else None)
    if main and main.get("id"):
        c = await _api(acc, f"/api/v4/contacts/{int(main['id'])}")
        out.update(contact_name=c.get("name"), phone=_field(c, "PHONE"), email=_field(c, "EMAIL"))
    companies = ((lead.get("_embedded") or {}).get("companies")) or []
    if companies and isinstance(companies[0], dict):
        out["company"] = companies[0].get("name")
    return out


async def handle(session: AsyncSession, acc: IntegrationAccount, form: dict) -> dict:
    """Apply one amoCRM webhook. New leads are created; status changes are noted on leads we already have."""
    domain = clean_domain((acc.config or {}).get("domain"))
    sent_from = str(((form.get("account") or {}).get("subdomain")) or "").lower()
    if domain and sent_from and not domain.startswith(sent_from + "."):
        raise ChannelError(f"webhook from another amoCRM account: {sent_from}")
    leads = form.get("leads") or {}
    created, updated = [], []
    for item in _items(leads.get("add")):
        try:
            amo_id = int(item.get("id"))
        except (TypeError, ValueError):
            continue
        if not await channels.once(session, "amocrm", f"lead:{amo_id}:add", "lead.add", item):
            continue
        try:
            info = await _details(acc, amo_id)
        except ChannelError as exc:
            channels.failed(acc, f"amoCRM lead {amo_id}: {exc}")
            info = {}
        name = info.get("name") or item.get("name")
        lead, is_new = await channels.intake(
            session, acc, source="amocrm", external_source="amocrm", external_id=str(amo_id), amo_id=amo_id,
            title=name, contact_name=info.get("contact_name"), phone=info.get("phone"), email=info.get("email"),
            company=info.get("company"),
            extra={"amo": {"id": amo_id, "price": info.get("price") or item.get("price"),
                           "pipeline_id": info.get("pipeline_id") or item.get("pipeline_id"),
                           "status_id": info.get("status_id") or item.get("status_id")}},
            via="amoCRM",
        )
        if lead is not None:
            (created if is_new else updated).append(lead.id)
    for kind in ("status", "update"):
        for item in _items(leads.get(kind)):
            try:
                amo_id = int(item.get("id"))
            except (TypeError, ValueError):
                continue
            lead = await session.scalar(select(Lead).where(Lead.amo_id == amo_id).with_for_update())
            if lead is None:
                continue
            amo = dict((lead.extra or {}).get("amo") or {})
            amo.update({k: item[k] for k in ("status_id", "pipeline_id", "price") if item.get(k) not in (None, "")})
            lead.extra = {**(lead.extra or {}), "amo": amo}
            updated.append(lead.id)
    return {"created": created, "updated": sorted(set(updated))}
