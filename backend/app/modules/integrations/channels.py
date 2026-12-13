"""Outside lead sources (amoCRM, Meta/Instagram, OnlinePBX telephony): their accounts and how a lead comes in.

Keys are entered in Settings > Integrations, sealed with `secretbox` and never sent
back to the browser. Every source lands in the same place: one Cora lead per outside
record (unique `external_source` + `external_id`), linked to a hand-made lead with the
same phone instead of duplicating it, assigned and announced like a bot lead.
"""

import hashlib
import secrets as pysecrets
from typing import Any

import httpx
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db import utcnow
from app.core.secretbox import SecretBoxError, open_box, seal
from app.modules.audit.service import record, snapshot
from app.modules.auth.models import User
from app.modules.crm.models import Lead
from app.modules.crm.service import add_event, apply_stage, default_pipeline, first_stage
from app.modules.integrations.models import BotMessage, IntegrationAccount, IntegrationEvent
from app.modules.integrations.service import _clip, _recipients, _responsible
from app.modules.notifications.service import notify_many

# provider -> (config fields, secret fields)
PROVIDERS: dict[str, tuple[tuple[str, ...], tuple[str, ...]]] = {
    "amocrm": (("domain", "responsible_id"), ("access_token",)),
    "meta": (("page_id", "ig_user_id", "responsible_id", "dm", "comments", "lead_ads"), ("app_secret", "page_token")),
    "onlinepbx": (("domain", "responsible_id", "extensions", "create_leads", "missed_tasks"), ("api_key",)),
    "whatsapp": (("phone_number_id", "responsible_id"), ("access_token", "app_secret")),
    "webform": (("responsible_id", "redirect_url"), ()),
    "sms": (("provider", "email", "login", "sender", "responsible_id"), ("password", "api_token")),
}
TIMEOUT = httpx.Timeout(10.0, connect=5.0)


class ChannelError(Exception):
    """An outside API refused or failed; the message is safe to show to an admin."""


async def account(session: AsyncSession, provider: str, *, lock: bool = False) -> IntegrationAccount:
    stmt = select(IntegrationAccount).where(IntegrationAccount.provider == provider)
    acc = await session.scalar(stmt.with_for_update() if lock else stmt)
    if acc is None:
        acc = IntegrationAccount(provider=provider, enabled=False, config={}, webhook_token=new_token())
        session.add(acc)
        await session.flush()
    return acc


def new_token() -> str:
    return pysecrets.token_urlsafe(32)


def keys(acc: IntegrationAccount) -> dict:
    try:
        return open_box(acc.secrets)
    except (SecretBoxError, ValueError):
        return {}


def set_keys(acc: IntegrationAccount, changes: dict[str, str | None]) -> None:
    """`""` or a missing key keeps the stored value, `None` clears it."""
    current = keys(acc)
    for name, value in changes.items():
        if value is None:
            current.pop(name, None)
        elif value.strip():
            current[name] = value.strip()
    acc.secrets = seal(current) if current else None


def failed(acc: IntegrationAccount, message: str) -> None:
    acc.last_error = message[:300]
    acc.last_error_at = utcnow()


def seen_event(acc: IntegrationAccount) -> None:
    acc.events_count = (acc.events_count or 0) + 1
    acc.last_event_at = utcnow()


# ------------------------------------------------------------------ outside HTTP (patched in tests)
async def get_json(url: str, params: dict | None = None, headers: dict | None = None) -> dict:
    try:
        async with httpx.AsyncClient(timeout=TIMEOUT) as client:
            r = await client.get(url, params=params, headers=headers)
    except httpx.HTTPError as exc:
        raise ChannelError(f"network: {exc.__class__.__name__}") from exc
    return _json(r)


async def post_json(url: str, body: dict, params: dict | None = None, headers: dict | None = None) -> dict:
    try:
        async with httpx.AsyncClient(timeout=TIMEOUT) as client:
            r = await client.post(url, json=body, params=params, headers=headers)
    except httpx.HTTPError as exc:
        raise ChannelError(f"network: {exc.__class__.__name__}") from exc
    return _json(r)


async def post_form(url: str, data: dict, headers: dict | None = None) -> dict:
    try:
        async with httpx.AsyncClient(timeout=TIMEOUT) as client:
            r = await client.post(url, data=data, headers=headers)
    except httpx.HTTPError as exc:
        raise ChannelError(f"network: {exc.__class__.__name__}") from exc
    return _json(r)


def _json(r: httpx.Response) -> dict:
    try:
        data = r.json() if r.content else {}
    except ValueError:
        data = {}
    if r.status_code >= 400:
        err = (data.get("error") or {}) if isinstance(data, dict) else {}
        msg = err.get("message") if isinstance(err, dict) else None
        raise ChannelError(f"HTTP {r.status_code}: {(msg or (data.get('title') if isinstance(data, dict) else '') or r.reason_phrase)}"[:200])
    return data if isinstance(data, dict) else {"data": data}


# ------------------------------------------------------------------ leads
async def once(session: AsyncSession, source: str, key: str, event: str, payload: dict) -> bool:
    """True the first time this outside event is seen (webhooks are retried)."""
    key = f"{source}:{key}"[:200]
    if await session.scalar(select(IntegrationEvent.id).where(IntegrationEvent.idempotency_key == key)):
        return False
    session.add(IntegrationEvent(source=source, idempotency_key=key, event=event[:64], payload=payload))
    await session.flush()
    return True


async def _owner(session: AsyncSession, acc: IntegrationAccount) -> int | None:
    uid = (acc.config or {}).get("responsible_id")
    if uid:
        user = await session.get(User, int(uid))
        if user is not None and user.is_active:
            return user.id
    return await _responsible(session)


async def intake(session: AsyncSession, acc: IntegrationAccount, *, source: str, external_source: str, external_id: str,
                 title: str | None, contact_name: str | None = None, phone: str | None = None, email: str | None = None,
                 company: str | None = None, region: str | None = None, extra: dict | None = None,
                 amo_id: int | None = None, via: str) -> tuple[Lead | None, bool]:
    """Find or create the lead behind an outside record. Returns (lead, created)."""
    phone, email = _clip(phone, 32), _clip(email, 254)
    lead = await session.scalar(select(Lead).where(Lead.external_source == external_source,
                                                   Lead.external_id == external_id).with_for_update())
    if lead is None and amo_id is not None:
        lead = await session.scalar(select(Lead).where(Lead.amo_id == amo_id).with_for_update())
    if lead is None and phone:
        lead = await session.scalar(
            select(Lead).where(Lead.phone == phone, Lead.external_id.is_(None), Lead.archived_at.is_(None),
                               Lead.status == "open").order_by(Lead.id.desc()).with_for_update())
        if lead is not None:
            lead.external_source, lead.external_id = external_source, external_id
    if lead is not None:
        for field, value in (("contact_name", contact_name), ("phone", phone), ("email", email),
                             ("company", company), ("region", region)):
            if value and not getattr(lead, field):
                setattr(lead, field, _clip(value, 200))
        if amo_id is not None and lead.amo_id is None:
            lead.amo_id = amo_id
        if extra:
            lead.extra = {**(lead.extra or {}), **extra}
        lead.last_touch_at = utcnow()
        return lead, False

    responsible_id = await _owner(session, acc)
    if responsible_id is None:
        return None, False
    pipeline = await default_pipeline(session)
    stage = await first_stage(session, pipeline.id)
    lead = Lead(
        title=_clip(title, 200) or _clip(contact_name, 200) or phone or f"{source} #{external_id}",
        contact_name=_clip(contact_name, 200), phone=phone, email=email, company=_clip(company, 200),
        region=_clip(region, 80), source=source, responsible_id=responsible_id, origin_tag=external_source,
        external_source=external_source, external_id=external_id, amo_id=amo_id, extra=extra or {},
    )
    apply_stage(lead, stage)
    lead.last_touch_at = utcnow()
    session.add(lead)
    await session.flush()
    add_event(session, lead, "created", None, source=source, stage_id=stage.id, responsible_id=responsible_id, via=via)
    record(session, actor_id=None, action="lead.create", entity=lead, after=snapshot(lead), meta={"source": via})
    await notify_many(session, await _recipients(session, responsible_id), type="lead.new",
                      title=f"Новый лид: {lead.title}", body=via,
                      params={"name": lead.title, "source": lead.source, "region": lead.region or ""},
                      entity_type="lead", entity_id=lead.id)
    return lead, True


async def store_line(session: AsyncSession, conversation_id: str, role: str, text: str, *, key: str,
                     author: str | None = None, sent_at=None) -> None:
    """One chat line, kept once per outside message id."""
    text = _clip(text, 4000)
    if not text:
        return
    digest = hashlib.sha1(key.encode()).hexdigest()[:32]
    await session.execute(insert(BotMessage).values(
        conversation_id=conversation_id, role=role, text=text, sent_at=sent_at or utcnow(), digest=digest,
        author=_clip(author, 120),
    ).on_conflict_do_nothing(constraint="uq_bot_messages_digest"))


def view(acc: IntegrationAccount) -> dict:
    """What the settings page may see: never the keys, only whether they are set."""
    fields, secret_fields = PROVIDERS[acc.provider]
    stored = keys(acc)
    path = {"amocrm": f"/api/v1/integrations/amocrm/webhook/{acc.webhook_token}",
            "meta": "/api/v1/integrations/meta/webhook",
            "onlinepbx": f"/api/v1/integrations/onlinepbx/webhook/{acc.webhook_token}",
            "whatsapp": "/api/v1/integrations/whatsapp/webhook",
            "webform": f"/api/v1/integrations/webform/{acc.webhook_token}",
            "sms": None}[acc.provider]
    return {
        "provider": acc.provider,
        "enabled": acc.enabled,
        "config": {k: (acc.config or {}).get(k) for k in fields},
        "secrets_set": {k: bool(stored.get(k)) for k in secret_fields},
        "webhook_path": path,
        "verify_token": acc.webhook_token if acc.provider in ("meta", "onlinepbx", "whatsapp") else None,
        "events_count": acc.events_count or 0,
        "last_event_at": acc.last_event_at,
        "last_error": acc.last_error,
        "last_error_at": acc.last_error_at,
        "updated_at": acc.updated_at,
    }


def any_value(d: Any, *names: str) -> Any:
    for n in names:
        if isinstance(d, dict) and d.get(n) not in (None, ""):
            return d[n]
    return None
