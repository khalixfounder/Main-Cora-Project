"""Meta (Instagram) -> Cora: Direct messages, post comments and Lead Ads forms become leads.

Meta calls one webhook for everything, signed with the app secret
(`X-Hub-Signature-256: sha256=<hex>`); the subscription is confirmed with our verify
token. Direct chats show up in Chats and staff answer them from there (Graph API,
page access token). A comment opens a chat too: the answer goes as a private reply.
"""

import hashlib
import hmac
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.crm.models import Lead
from app.modules.integrations import channels
from app.modules.integrations.channels import ChannelError, any_value
from app.modules.integrations.models import IntegrationAccount
from app.modules.notifications.service import notify_many
from app.modules.integrations.service import _clip, _recipients

GRAPH = "https://graph.facebook.com/v21.0"
MAX_ITEMS = 50
ATTACH = {"image": "photo", "video": "video", "audio": "voice", "file": "document", "ig_reel": "video", "share": "file"}


def valid_signature(app_secret: str | None, body: bytes, header: str | None) -> bool:
    if not app_secret or not header:
        return False
    expected = "sha256=" + hmac.new(app_secret.encode(), body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, header.strip())


def _on(acc: IntegrationAccount, name: str) -> bool:
    return (acc.config or {}).get(name) is not False  # every source is on unless switched off


def _token(acc: IntegrationAccount) -> str:
    token = channels.keys(acc).get("page_token")
    if not token:
        raise ChannelError("Page access token is not set")
    return token


async def check(acc: IntegrationAccount) -> dict:
    me = await channels.get_json(f"{GRAPH}/me", {"fields": "id,name", "access_token": _token(acc)})
    out = {"ok": True, "page": me.get("name"), "id": me.get("id")}
    ig = (acc.config or {}).get("ig_user_id")
    if ig:
        info = await channels.get_json(f"{GRAPH}/{ig}", {"fields": "username", "access_token": _token(acc)})
        out["instagram"] = info.get("username")
    return out


def _when(ms: Any) -> datetime | None:
    try:
        return datetime.fromtimestamp(int(ms) / 1000, tz=timezone.utc)
    except (TypeError, ValueError, OverflowError, OSError):
        return None


async def _profile(acc: IntegrationAccount, igsid: str) -> dict:
    try:
        return await channels.get_json(f"{GRAPH}/{igsid}", {"fields": "name,username", "access_token": _token(acc)})
    except ChannelError:
        return {}


async def _announce(session: AsyncSession, lead: Lead, text: str, conv: str) -> None:
    """A new message on a lead we already had: the owner hears about it (once an hour per chat)."""
    hour = datetime.now(timezone.utc).strftime("%Y%m%d%H")
    await notify_many(session, await _recipients(session, lead.responsible_id), type="lead.message",
                      title=f"Instagram: {lead.title}", body=text[:140], params={"name": lead.title},
                      entity_type="lead", entity_id=lead.id, dedupe_key=f"ig:{conv}:{hour}")


async def _dm(session: AsyncSession, acc: IntegrationAccount, m: dict, result: dict) -> None:
    msg = m.get("message") or {}
    if not isinstance(msg, dict) or not msg.get("mid") or msg.get("is_deleted"):
        return
    own = str((acc.config or {}).get("ig_user_id") or "")
    echo = bool(msg.get("is_echo"))
    customer = str(((m.get("recipient") if echo else m.get("sender")) or {}).get("id") or "")
    if not customer or customer == own:
        return
    if not await channels.once(session, "instagram", f"mid:{msg['mid']}", "instagram.message", m):
        return
    text = _clip(msg.get("text"), 4000)
    for a in msg.get("attachments") or []:
        if isinstance(a, dict):
            url = (a.get("payload") or {}).get("url") or ""
            line = f"[{ATTACH.get(a.get('type'), 'file')}] {url}".strip()
            text = f"{text}\n{line}" if text else line
    if not text:
        return
    conv = f"ig:{customer}"
    lead = await session.scalar(select(Lead).where(Lead.external_source == "instagram", Lead.external_id == conv))
    if lead is None and not echo:
        p = await _profile(acc, customer)
        lead, _ = await channels.intake(
            session, acc, source="instagram", external_source="instagram", external_id=conv,
            title=p.get("name") or (f"@{p['username']}" if p.get("username") else None) or f"Instagram {customer[-6:]}",
            contact_name=p.get("name"), extra={"instagram": {"igsid": customer, "username": p.get("username")}},
            via="Instagram Direct",
        )
        if lead is not None:
            result["created"].append(lead.id)
    elif lead is not None and not echo:
        lead.last_touch_at = channels.utcnow()
        await _announce(session, lead, text, conv)
    await channels.store_line(session, conv, "assistant" if echo else "user",
                              f"[manager] {text}" if echo else text, key=f"ig:{msg['mid']}",
                              author="Instagram" if echo else None, sent_at=_when(m.get("timestamp")))


async def _comment(session: AsyncSession, acc: IntegrationAccount, value: dict, result: dict) -> None:
    who = value.get("from") or {}
    uid, cid = str(who.get("id") or ""), str(value.get("id") or "")
    own = str((acc.config or {}).get("ig_user_id") or "")
    text = _clip(value.get("text"), 2000)
    if not uid or not cid or not text or uid == own:
        return
    if not await channels.once(session, "instagram", f"comment:{cid}", "instagram.comment", value):
        return
    conv = f"igc:{uid}"
    username = _clip(who.get("username"), 100)
    lead, created = await channels.intake(
        session, acc, source="instagram", external_source="instagram", external_id=conv,
        title=f"@{username}" if username else f"Instagram {uid[-6:]}",
        extra={"instagram": {"user_id": uid, "username": username, "last_comment_id": cid,
                             "media_id": (value.get("media") or {}).get("id")}},
        via="Instagram comment",
    )
    if lead is None:
        return
    if created:
        result["created"].append(lead.id)
    else:
        await _announce(session, lead, text, conv)
    await channels.store_line(session, conv, "user", f"💬 {text}", key=f"igc:{cid}")


FORM_FIELDS = {
    "contact_name": ("full_name", "name", "полное_имя", "ism"),
    "phone": ("phone_number", "phone", "телефон", "telefon"),
    "email": ("email",),
    "region": ("city", "город", "shahar"),
    "company": ("company_name", "company"),
}


async def _leadgen(session: AsyncSession, acc: IntegrationAccount, value: dict, result: dict) -> None:
    lid = str(value.get("leadgen_id") or "")
    if not lid or not await channels.once(session, "meta", f"leadgen:{lid}", "meta.leadgen", value):
        return
    data: dict = {}
    try:
        data = await channels.get_json(f"{GRAPH}/{lid}", {
            "fields": "field_data,platform,ad_name,form_id,created_time", "access_token": _token(acc)})
    except ChannelError as exc:
        channels.failed(acc, f"Lead Ads {lid}: {exc}")
    answers = {str(f.get("name", "")).lower(): ", ".join(str(v) for v in f.get("values") or [])
               for f in data.get("field_data") or [] if isinstance(f, dict)}
    picked = {k: any_value(answers, *names) for k, names in FORM_FIELDS.items()}
    if not picked["contact_name"] and (answers.get("first_name") or answers.get("last_name")):
        picked["contact_name"] = f"{answers.get('first_name', '')} {answers.get('last_name', '')}".strip()
    platform = str(data.get("platform") or "").lower()
    lead, created = await channels.intake(
        session, acc, source="instagram" if platform in ("ig", "instagram") else "facebook",
        external_source="meta_leadgen", external_id=lid, title=picked["contact_name"] or picked["phone"] or f"Lead Ads #{lid}",
        extra={"lead_ads": {"id": lid, "form_id": data.get("form_id") or value.get("form_id"), "ad": data.get("ad_name"),
                            "platform": platform or None, "answers": answers}},
        via="Lead Ads", **picked,
    )
    if lead is not None and created:
        result["created"].append(lead.id)


async def handle(session: AsyncSession, acc: IntegrationAccount, payload: dict) -> dict:
    result: dict = {"created": []}
    obj = payload.get("object")
    for entry in (payload.get("entry") or [])[:MAX_ITEMS]:
        if not isinstance(entry, dict):
            continue
        if obj == "instagram" and _on(acc, "dm"):
            for m in (entry.get("messaging") or [])[:MAX_ITEMS]:
                if isinstance(m, dict):
                    await _dm(session, acc, m, result)
        for ch in (entry.get("changes") or [])[:MAX_ITEMS]:
            if not isinstance(ch, dict) or not isinstance(ch.get("value"), dict):
                continue
            if obj == "instagram" and ch.get("field") == "comments" and _on(acc, "comments"):
                await _comment(session, acc, ch["value"], result)
            elif obj == "page" and ch.get("field") == "leadgen" and _on(acc, "lead_ads"):
                await _leadgen(session, acc, ch["value"], result)
    return result


async def send(acc: IntegrationAccount, conv: str, text: str, lead: Lead | None) -> dict:
    """Answer an Instagram chat: a Direct message, or a private reply to the customer's last comment."""
    if conv.startswith("ig:"):
        recipient: dict = {"id": conv[3:]}
    elif conv.startswith("igc:"):
        cid = (((lead.extra or {}) if lead else {}).get("instagram") or {}).get("last_comment_id")
        if not cid:
            raise ChannelError("No comment to answer")
        recipient = {"comment_id": cid}
    else:
        raise ChannelError("Not an Instagram chat")
    page = (acc.config or {}).get("page_id") or "me"
    return await channels.post_json(f"{GRAPH}/{page}/messages", {"recipient": recipient, "message": {"text": text}},
                                    params={"access_token": _token(acc)})
