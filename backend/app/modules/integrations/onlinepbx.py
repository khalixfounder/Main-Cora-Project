"""OnlinePBX telephony: click-to-call from Cora and every call written onto its lead.

Click-to-call: Cora asks OnlinePBX (`call/now.json`) to ring the manager's extension first and,
once picked up, the customer. API keys: `auth.json` trades the API key for `key_id` + `key`,
later requests carry `x-pbx-authentication: key_id:key` (api.onlinepbx.ru).

Webhook: OnlinePBX posts call events to a URL holding our long random token (the same token
may also come as the `X-Pbx-Token` header, from the webhook's Secret Token field). The field
names of the event are read loosely (several spellings), because the payload is not documented
in one place: what matters is the call id, both numbers, the direction, talk time and recording.
"""

import re
import time
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db import utcnow
from app.modules.audit.service import record, snapshot
from app.modules.auth.models import User
from app.modules.crm.models import Lead, Task
from app.modules.crm.service import add_event
from app.modules.integrations import channels
from app.modules.integrations.channels import ChannelError
from app.modules.integrations.models import IntegrationAccount
from app.modules.integrations.service import _clip, _recipients
from app.modules.notifications.service import notify, notify_many

API = "https://api.onlinepbx.ru"
DOMAIN_RE = re.compile(r"^[a-z0-9][a-z0-9-]{0,62}\.(onpbx\.ru|onlinepbx\.ru)$")
EXT_RE = re.compile(r"^\d{1,8}$")
SOURCE = "onlinepbx"
KEY_TTL = 30 * 60
# (domain, api key) -> (key_id, key, fetched at); per process, refreshed when refused
_keys: dict[tuple[str, str], tuple[str, str, float]] = {}


def clean_domain(value: Any) -> str | None:
    """`https://Acme.onpbx.ru/` -> `acme.onpbx.ru`; anything else is refused (no requests to other hosts)."""
    if not value:
        return None
    text = re.sub(r"^https?://", "", str(value).strip().lower()).split("/")[0]
    return text if DOMAIN_RE.match(text) else None


def digits(value: Any) -> str:
    return re.sub(r"\D", "", str(value or ""))


def _ok(data: dict) -> bool:
    return str(data.get("status", "1")) in ("1", "true", "True")


def _error(data: dict) -> str:
    return str(data.get("comment") or data.get("message") or data.get("errorCode") or "refused")[:150]


async def _auth(acc: IntegrationAccount, *, fresh: bool = False) -> tuple[str, str, str]:
    domain = clean_domain((acc.config or {}).get("domain"))
    api_key = channels.keys(acc).get("api_key")
    if not domain or not api_key:
        raise ChannelError("OnlinePBX domain or API key is not set")
    cached = _keys.get((domain, api_key))
    if cached and not fresh and time.monotonic() - cached[2] < KEY_TTL:
        return domain, cached[0], cached[1]
    data = await channels.post_form(f"{API}/{domain}/auth.json", {"auth_key": api_key})
    inner = data.get("data") if isinstance(data.get("data"), dict) else {}
    if not _ok(data) or not inner.get("key_id") or not inner.get("key"):
        raise ChannelError(f"OnlinePBX refused the API key: {_error(data)}")
    _keys[(domain, api_key)] = (str(inner["key_id"]), str(inner["key"]), time.monotonic())
    return domain, str(inner["key_id"]), str(inner["key"])


async def _api(acc: IntegrationAccount, path: str, form: dict) -> dict:
    for attempt in (0, 1):
        domain, key_id, key = await _auth(acc, fresh=attempt == 1)
        data = await channels.post_form(f"{API}/{domain}/{path}", form,
                                        headers={"x-pbx-authentication": f"{key_id}:{key}", "Accept": "application/json"})
        if _ok(data):
            return data
        if attempt == 0 and "auth" in _error(data).lower():
            continue  # the session key expired: get a new one once
        raise ChannelError(f"OnlinePBX: {_error(data)}")
    raise ChannelError("OnlinePBX: refused")


async def check(acc: IntegrationAccount) -> dict:
    domain, _, _ = await _auth(acc, fresh=True)
    return {"ok": True, "account": domain}


async def call_now(acc: IntegrationAccount, extension: str, phone: str) -> dict:
    """Ring `extension`; when it answers, OnlinePBX dials `phone`."""
    return await _api(acc, "call/now.json", {"from": extension, "to": phone})


def extension_of(acc: IntegrationAccount, user_id: int) -> str | None:
    return ((acc.config or {}).get("extensions") or {}).get(str(user_id))


def _user_by_ext(acc: IntegrationAccount, ext: str | None) -> int | None:
    if not ext:
        return None
    for uid, e in ((acc.config or {}).get("extensions") or {}).items():
        if e == ext:
            return int(uid)
    return None


# ------------------------------------------------------------------ webhook
def _pick(d: dict, *names: str) -> Any:
    return channels.any_value(d, *names)


def parse_call(payload: dict) -> dict:
    """Any reasonable OnlinePBX event -> {uuid, phase, direction, client, extension, talk, record, cause}."""
    d = dict(payload)
    if isinstance(d.get("data"), dict):
        d = {**d, **d["data"]}
    event = str(_pick(d, "event", "call_event", "state", "status_event", "type") or "").lower()
    caller = digits(_pick(d, "caller_number", "caller_id_number", "caller", "from", "src", "from_number"))
    callee = digits(_pick(d, "callee_number", "destination_number", "callee", "to", "dst", "to_number", "called"))
    raw_dir = str(_pick(d, "direction", "call_type", "call_direction", "type") or "").lower()
    if raw_dir.startswith("in"):
        direction = "in"
    elif raw_dir.startswith("out"):
        direction = "out"
    elif caller and len(caller) <= 6 < len(callee):
        direction = "out"
    else:
        direction = "in"
    client, ext = (caller, callee) if direction == "in" else (callee, caller)
    if len(ext) > 6:  # an outside line took the call: the extension is not known
        ext = digits(_pick(d, "extension", "user", "internal", "answered_by")) or ""
    talk = _pick(d, "billsec", "talk_time", "talk_duration", "conversation_time")
    total = _pick(d, "duration", "call_duration")
    ended = any(w in event for w in ("end", "hangup", "finish", "complete")) or (
        not event and (talk is not None or total is not None))
    started = any(w in event for w in ("start", "ring", "incom", "new"))
    try:
        talk_s = int(float(talk)) if talk is not None else None
    except (TypeError, ValueError):
        talk_s = None
    try:
        total_s = int(float(total)) if total is not None else None
    except (TypeError, ValueError):
        total_s = None
    rec = _pick(d, "record_url", "recording_url", "record", "recording", "download_url", "record_link")
    rec = str(rec) if isinstance(rec, str) and rec.startswith("https://") else None
    return {
        "uuid": str(_pick(d, "uuid", "call_uuid", "call_id", "id") or "")[:64],
        "phase": "end" if ended else "start" if started else (event or "event")[:20],
        "direction": direction, "client": client[:20], "extension": ext[:8] or None,
        "talk": talk_s, "duration": total_s, "record": _clip(rec, 500),
        "cause": _clip(_pick(d, "hangup_cause", "cause", "disposition"), 40),
    }


async def find_lead(session: AsyncSession, phone: str) -> Lead | None:
    """The newest lead whose phone ends in the same 9 digits (formatting and country code ignored)."""
    tail = phone[-9:]
    if len(tail) < 7:
        return None
    clean = func.regexp_replace(Lead.phone, r"\D", "", "g")
    return await session.scalar(
        select(Lead).where(clean.like(f"%{tail}"), Lead.archived_at.is_(None))
        .order_by((Lead.status == "open").desc(), Lead.id.desc()).limit(1).with_for_update())


async def handle(session: AsyncSession, acc: IntegrationAccount, payload: dict) -> dict:
    call = parse_call(payload)
    if not call["client"]:
        return {"skipped": "no outside number"}
    key = f"{call['uuid'] or call['client'] + ':' + str(int(time.time() // 60))}:{call['phase']}"
    if not await channels.once(session, SOURCE, key, f"call.{call['phase']}", payload):
        return {"duplicate": True}
    cfg = acc.config or {}
    user_id = _user_by_ext(acc, call["extension"])
    if user_id is not None:
        user = await session.get(User, user_id)
        user_id = user.id if user is not None and user.is_active else None
    lead = await find_lead(session, call["client"])
    created = False
    if lead is None and call["direction"] == "in" and cfg.get("create_leads", True):
        phone = "+" + call["client"] if len(call["client"]) > 9 else call["client"]
        lead, created = await channels.intake(
            session, acc, source="phone", external_source=SOURCE, external_id=call["client"],
            title=phone, phone=phone, via="OnlinePBX")
    if lead is None:
        return {"lead_id": None}

    if call["phase"] == "start" and call["direction"] == "in":
        await notify_many(session, await _recipients(session, user_id or lead.responsible_id), type="call.incoming",
                          title=f"Входящий звонок: {lead.title}", body=lead.phone or "",
                          params={"name": lead.title, "phone": lead.phone or ""}, entity_type="lead", entity_id=lead.id)
    elif call["phase"] == "end":
        answered = bool(call["talk"]) if call["talk"] is not None else call["cause"] in (None, "normal_clearing")
        add_event(session, lead, "call", user_id, direction=call["direction"], answered=answered,
                  talk=call["talk"], duration=call["duration"], record=call["record"], extension=call["extension"],
                  phone=call["client"], uuid=call["uuid"], via=SOURCE)
        lead.last_touch_at = utcnow()
        if not answered and call["direction"] == "in" and cfg.get("missed_tasks", True):
            task = Task(title=f"Перезвонить: {lead.title}"[:300], due_at=utcnow(), responsible_id=lead.responsible_id,
                        created_by_id=None, lead_id=lead.id, description=f"Пропущенный звонок с {lead.phone or call['client']}")
            session.add(task)
            await session.flush()
            add_event(session, lead, "task_created", None, task_id=task.id, title=task.title, via=SOURCE)
            record(session, actor_id=None, action="task.create", entity=task, after=snapshot(task), meta={"source": SOURCE})
            await notify(session, user_id=lead.responsible_id, type="task.assigned", title=f"Новая задача: {task.title}",
                         params={"name": task.title}, entity_type="task", entity_id=task.id)
    return {"lead_id": lead.id, "created": created, "phase": call["phase"]}
