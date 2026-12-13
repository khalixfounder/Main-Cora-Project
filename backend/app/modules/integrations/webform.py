"""A lead form on the company's website (own site, Tilda, WordPress...) -> a Cora lead.

The form posts (HTML form or JSON fetch) to a URL holding our long random token. Field names
are read loosely in uz/ru/en; UTM tags and the page address are kept on the lead. A hidden
`_gotcha` field filled in means a bot: the request is accepted and dropped.
"""

import re
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.crm.service import add_event
from app.modules.integrations import channels
from app.modules.integrations.models import IntegrationAccount
from app.modules.integrations.service import _clip

SOURCE = "webform"
FIELDS = {
    "contact_name": ("name", "full_name", "fio", "ism", "ismi", "имя", "фио", "your-name", "first_name"),
    "phone": ("phone", "tel", "telephone", "phone_number", "telefon", "телефон", "your-phone", "mobile"),
    "email": ("email", "e-mail", "mail", "почта", "your-email"),
    "company": ("company", "kompaniya", "компания", "organization", "firma"),
    "region": ("city", "region", "shahar", "viloyat", "город", "регион"),
}
MESSAGE = ("message", "comment", "izoh", "xabar", "text", "комментарий", "сообщение", "your-message", "question")
UTM = ("utm_source", "utm_medium", "utm_campaign", "utm_content", "utm_term")
PAGE = ("page", "page_url", "url", "referer", "referrer", "formname", "form_name", "tranid")


def _lower(payload: dict) -> dict:
    return {str(k).strip().lower(): v for k, v in payload.items() if isinstance(v, (str, int, float))}


def parse(payload: dict) -> dict:
    d = _lower(payload)
    out: dict[str, Any] = {k: _clip(channels.any_value(d, *names), 200) for k, names in FIELDS.items()}
    if not out["contact_name"] and (d.get("last_name") or d.get("surname")):
        out["contact_name"] = _clip(f"{d.get('first_name', '')} {d.get('last_name') or d.get('surname')}", 200)
    phone = out["phone"]
    if phone:
        digits = re.sub(r"\D", "", phone)
        out["phone"] = (("+" + digits) if len(digits) > 9 else digits)[:32] if len(digits) >= 7 else None
    email = out["email"]
    out["email"] = email if email and re.match(r"^[^@\s]+@[^@\s]+\.[^@\s]+$", email) else None
    out["message"] = _clip(channels.any_value(d, *MESSAGE), 2000)
    out["utm"] = {k: _clip(d[k], 120) for k in UTM if d.get(k)}
    out["page"] = _clip(channels.any_value(d, *PAGE), 300)
    out["bot"] = bool(d.get("_gotcha") or d.get("_honeypot"))
    out["test"] = d.get("test") == "test" and len(d) <= 2  # Tilda's "check the webhook" ping
    return out


async def handle(session: AsyncSession, acc: IntegrationAccount, payload: dict) -> dict:
    form = parse(payload)
    if form["bot"] or form["test"]:
        return {"lead_id": None}
    if not form["phone"] and not form["email"]:
        return {"lead_id": None, "error": "phone_or_email_required"}
    key = re.sub(r"\D", "", form["phone"] or "") or (form["email"] or "").lower()
    lead, created = await channels.intake(
        session, acc, source="website", external_source=SOURCE, external_id=key[:64],
        title=form["company"] or form["contact_name"] or form["phone"] or form["email"],
        contact_name=form["contact_name"], phone=form["phone"], email=form["email"], company=form["company"],
        region=form["region"], extra={"webform": {"utm": form["utm"], "page": form["page"]}}, via="Sayt formasi")
    if lead is None:
        return {"lead_id": None}
    parts = [form["message"], form["page"] and f"🔗 {form['page']}",
             form["utm"] and "UTM: " + ", ".join(f"{k.removeprefix('utm_')}={v}" for k, v in form["utm"].items())]
    text = "\n".join(p for p in parts if p)
    if text:
        add_event(session, lead, "note", None, text=f"🌐 {text}", kind="message", via=SOURCE)
    return {"lead_id": lead.id, "created": created}
