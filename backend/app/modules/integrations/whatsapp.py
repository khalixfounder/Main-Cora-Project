"""WhatsApp Business (Meta Cloud API) -> Cora: a customer who writes becomes a lead, the chat is in Chats.

Meta posts every message to one webhook, signed with the app secret (`X-Hub-Signature-256`),
after the subscription is confirmed with our verify token. Staff answer from Chats; Cloud API
accepts free text only within 24 hours of the customer's last message (later, a template is needed).
"""

import re
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.crm.models import Lead
from app.modules.integrations import channels
from app.modules.integrations.channels import ChannelError
from app.modules.integrations.models import IntegrationAccount
from app.modules.integrations.service import _clip, _recipients
from app.modules.notifications.service import notify_many

GRAPH = "https://graph.facebook.com/v21.0"
SOURCE = "whatsapp"
MAX_ITEMS = 50
MEDIA = {"image": "photo", "video": "video", "audio": "voice", "voice": "voice", "document": "document",
         "sticker": "sticker", "location": "location", "contacts": "contact"}


def _token(acc: IntegrationAccount) -> str:
    token = channels.keys(acc).get("access_token")
    if not token:
        raise ChannelError("WhatsApp access token is not set")
    return token


def _number_id(acc: IntegrationAccount) -> str:
    pid = (acc.config or {}).get("phone_number_id")
    if not pid:
        raise ChannelError("WhatsApp phone number id is not set")
    return str(pid)


async def check(acc: IntegrationAccount) -> dict:
    info = await channels.get_json(f"{GRAPH}/{_number_id(acc)}", {"fields": "display_phone_number,verified_name"},
                                   headers={"Authorization": f"Bearer {_token(acc)}"})
    return {"ok": True, "account": info.get("verified_name") or info.get("display_phone_number"),
            "phone": info.get("display_phone_number")}


def _when(ts: Any) -> datetime | None:
    try:
        return datetime.fromtimestamp(int(ts), tz=timezone.utc)
    except (TypeError, ValueError, OverflowError, OSError):
        return None


def _text(m: dict) -> str | None:
    kind = m.get("type")
    if kind == "text":
        return _clip((m.get("text") or {}).get("body"), 4000)
    if kind == "button":
        return _clip((m.get("button") or {}).get("text"), 4000)
    if kind == "interactive":
        i = m.get("interactive") or {}
        reply = i.get("button_reply") or i.get("list_reply") or {}
        return _clip(reply.get("title"), 4000)
    if kind == "location":
        loc = m.get("location") or {}
        return f"📍 {loc.get('latitude')}, {loc.get('longitude')} {loc.get('name') or ''}".strip()
    if kind in MEDIA:
        caption = (m.get(kind) or {}).get("caption") if isinstance(m.get(kind), dict) else None
        return f"[{MEDIA[kind]}]" + (f" {caption}" if caption else "")
    return f"[{kind}]" if kind else None


async def _message(session: AsyncSession, acc: IntegrationAccount, m: dict, names: dict, result: dict) -> None:
    wa_id = re.sub(r"\D", "", str(m.get("from") or ""))
    mid = str(m.get("id") or "")
    text = _text(m)
    if not wa_id or not mid or not text:
        return
    if not await channels.once(session, SOURCE, f"mid:{mid}", "whatsapp.message", m):
        return
    conv = f"wa:{wa_id}"
    lead = await session.scalar(select(Lead).where(Lead.external_source == SOURCE, Lead.external_id == conv))
    if lead is None:
        name = _clip(names.get(wa_id), 200)
        lead, created = await channels.intake(
            session, acc, source=SOURCE, external_source=SOURCE, external_id=conv, title=name or f"+{wa_id}",
            contact_name=name, phone=f"+{wa_id}", extra={"whatsapp": {"wa_id": wa_id}}, via="WhatsApp")
        if lead is not None and created:
            result["created"].append(lead.id)
    else:
        lead.last_touch_at = channels.utcnow()
        hour = datetime.now(timezone.utc).strftime("%Y%m%d%H")
        await notify_many(session, await _recipients(session, lead.responsible_id), type="lead.message",
                          title=f"WhatsApp: {lead.title}", body=text[:140], params={"name": lead.title},
                          entity_type="lead", entity_id=lead.id, dedupe_key=f"wa:{conv}:{hour}")
    await channels.store_line(session, conv, "user", text, key=f"wa:{mid}", sent_at=_when(m.get("timestamp")))


async def handle(session: AsyncSession, acc: IntegrationAccount, payload: dict) -> dict:
    result: dict = {"created": []}
    if payload.get("object") != "whatsapp_business_account":
        return result
    own = str((acc.config or {}).get("phone_number_id") or "")
    for entry in (payload.get("entry") or [])[:MAX_ITEMS]:
        for ch in ((entry or {}).get("changes") or [])[:MAX_ITEMS] if isinstance(entry, dict) else []:
            value = ch.get("value") if isinstance(ch, dict) else None
            if not isinstance(value, dict) or ch.get("field") != "messages":
                continue
            meta = value.get("metadata") or {}
            if own and meta.get("phone_number_id") and str(meta["phone_number_id"]) != own:
                continue  # another number of the same business account
            names = {re.sub(r"\D", "", str(c.get("wa_id") or "")): (c.get("profile") or {}).get("name")
                     for c in value.get("contacts") or [] if isinstance(c, dict)}
            for m in (value.get("messages") or [])[:MAX_ITEMS]:
                if isinstance(m, dict):
                    await _message(session, acc, m, names, result)
    return result


async def send(acc: IntegrationAccount, conv: str, text: str) -> dict:
    if not conv.startswith("wa:"):
        raise ChannelError("Not a WhatsApp chat")
    body = {"messaging_product": "whatsapp", "recipient_type": "individual", "to": conv[3:],
            "type": "text", "text": {"preview_url": False, "body": text}}
    data = await channels.post_json(f"{GRAPH}/{_number_id(acc)}/messages", body,
                                    headers={"Authorization": f"Bearer {_token(acc)}"})
    msgs = data.get("messages") or [{}]
    return {"message_id": (msgs[0] or {}).get("id")}
