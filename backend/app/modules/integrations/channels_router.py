"""Settings and webhooks of the outside lead sources (amoCRM, Meta/Instagram) and OnlinePBX telephony."""

import hmac
import json
import re
from typing import Literal

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import PlainTextResponse, RedirectResponse
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db import get_session, utcnow
from app.core.deps import Principal, get_principal, require
from app.core.errors import AppError, AuthError, NotFound
from app.modules.audit.service import record
from app.modules.customers.service import ensure_user
from app.modules.crm.service import add_event, get_lead_scoped
from app.modules.integrations import amocrm, channels, meta, onlinepbx, sms, webform, whatsapp
from app.modules.integrations.channels import PROVIDERS, ChannelError

router = APIRouter(prefix="/integrations", tags=["integrations"])
MAX_BODY = 512 * 1024
Provider = Literal["amocrm", "meta", "onlinepbx", "whatsapp", "webform", "sms"]
DIGITS = re.compile(r"^\d{1,32}$")


class ChannelIn(BaseModel):
    enabled: bool | None = None
    config: dict | None = None
    # "" keeps a stored key, null removes it; values are write-only.
    secrets: dict[str, str | None] | None = None


class BadConfig(AppError):
    status_code = 422
    code = "invalid_config"


async def _clean_config(session: AsyncSession, provider: str, current: dict, changes: dict) -> dict:
    fields, _ = PROVIDERS[provider]
    out = dict(current or {})
    for key, value in changes.items():
        if key not in fields:
            raise BadConfig(f"Unknown field: {key}", details={"field": key})
        if value in (None, ""):
            out.pop(key, None)
        elif key == "domain" and provider == "onlinepbx":
            domain = onlinepbx.clean_domain(value)
            if not domain:
                raise BadConfig("OnlinePBX domain must look like company.onpbx.ru", details={"field": key})
            out[key] = domain
        elif key == "domain":
            domain = amocrm.clean_domain(value)
            if not domain:
                raise BadConfig("amoCRM domain must look like company.amocrm.ru", details={"field": key})
            out[key] = domain
        elif key == "extensions":
            if not isinstance(value, dict):
                raise BadConfig("Must be a map of user id to extension", details={"field": key})
            exts: dict[str, str] = {}
            for uid, ext in value.items():
                ext = str(ext or "").strip()
                if not ext:
                    continue
                if not onlinepbx.EXT_RE.match(ext):
                    raise BadConfig("An extension is 1-8 digits", details={"field": key, "user_id": uid})
                if ext in exts.values():
                    raise BadConfig("Two people cannot share one extension", details={"field": key, "extension": ext})
                exts[str((await ensure_user(session, int(uid))).id)] = ext
            out[key] = exts
        elif key == "responsible_id":
            out[key] = (await ensure_user(session, int(value))).id
        elif key == "provider":
            if value not in sms.PROVIDERS:
                raise BadConfig("Unknown SMS provider", details={"field": key})
            out[key] = value
        elif key == "email":
            if not re.match(r"^[^@\s]+@[^@\s]+\.[^@\s]+$", str(value).strip()):
                raise BadConfig("Not an email address", details={"field": key})
            out[key] = str(value).strip()[:254]
        elif key in ("login", "sender"):
            text = str(value).strip()
            if not re.match(r"^[\w.\- ]{1,32}$", text):
                raise BadConfig("Letters, digits, dot, dash; up to 32", details={"field": key})
            out[key] = text
        elif key == "redirect_url":
            url = str(value).strip()
            if not re.match(r"^https?://[^\s]{3,300}$", url):
                raise BadConfig("Must be a web address (https://...)", details={"field": key})
            out[key] = url
        elif key in ("page_id", "ig_user_id", "phone_number_id"):
            if not DIGITS.match(str(value).strip()):
                raise BadConfig("Must be a numeric id", details={"field": key})
            out[key] = str(value).strip()
        elif key in ("dm", "comments", "lead_ads", "create_leads", "missed_tasks"):
            if not isinstance(value, bool):
                raise BadConfig("Must be true or false", details={"field": key})
            out[key] = value
    return out


REQUIRED_CONFIG = {"meta": ("page_id",), "amocrm": ("domain",), "onlinepbx": ("domain",),
                   "whatsapp": ("phone_number_id",), "webform": ()}


def required(acc) -> tuple[tuple[str, ...], tuple[str, ...]]:
    """(config, secrets) that must be filled in before switching on."""
    if acc.provider == "sms":
        return sms.REQUIRED[sms.provider(acc)]
    return REQUIRED_CONFIG[acc.provider], PROVIDERS[acc.provider][1]


@router.get("/channels")
async def list_channels(_: Principal = Depends(require("settings.manage")),
                        session: AsyncSession = Depends(get_session)) -> list[dict]:
    out = [channels.view(await channels.account(session, p)) for p in PROVIDERS]
    await session.commit()
    return out


@router.put("/channels/{provider}")
async def save_channel(provider: Provider, data: ChannelIn, principal: Principal = Depends(require("settings.manage")),
                       session: AsyncSession = Depends(get_session)) -> dict:
    acc = await channels.account(session, provider, lock=True)
    _, secret_fields = PROVIDERS[provider]
    changed: list[str] = []
    if data.config is not None:
        acc.config = await _clean_config(session, provider, acc.config, data.config)
        changed += [f"config.{k}" for k in data.config]
    if data.secrets:
        unknown = set(data.secrets) - set(secret_fields)
        if unknown:
            raise BadConfig(f"Unknown key: {sorted(unknown)[0]}")
        for v in data.secrets.values():
            if v is not None and len(v) > 2000:
                raise BadConfig("Key is too long")
        channels.set_keys(acc, data.secrets)
        changed += [f"secret.{k}" for k, v in data.secrets.items() if v is None or v.strip()]
    if data.enabled is not None:
        acc.enabled = data.enabled
        changed.append("enabled")
    if acc.enabled:
        # switching on (or keeping on) needs every key and the required ids; say which are missing
        have = channels.view(acc)["secrets_set"]
        need_config, need_secrets = required(acc)
        missing = [k for k in need_secrets if not have.get(k)]
        missing += [k for k in need_config if not (acc.config or {}).get(k)]
        if missing:
            raise BadConfig("Fill in the keys before switching on", code="missing_keys", details={"fields": missing})
    acc.updated_by_id = principal.id
    # Only names of what changed: key values never reach the audit log.
    record(session, actor_id=principal.id, action="integration.update", entity_type="integration",
           entity_id=provider, meta={"changed": changed, "enabled": acc.enabled})
    await session.commit()
    return channels.view(acc)


@router.post("/channels/{provider}/rotate")
async def rotate_token(provider: Provider, principal: Principal = Depends(require("settings.manage")),
                       session: AsyncSession = Depends(get_session)) -> dict:
    acc = await channels.account(session, provider, lock=True)
    acc.webhook_token = channels.new_token()
    record(session, actor_id=principal.id, action="integration.rotate", entity_type="integration", entity_id=provider)
    await session.commit()
    return channels.view(acc)


@router.post("/channels/{provider}/test")
async def test_channel(provider: Provider, _: Principal = Depends(require("settings.manage")),
                       session: AsyncSession = Depends(get_session)) -> dict:
    acc = await channels.account(session, provider, lock=True)
    try:
        if provider == "webform":
            return {"ok": True, "account": "webform"}
        checker = {"amocrm": amocrm.check, "meta": meta.check, "onlinepbx": onlinepbx.check,
                   "whatsapp": whatsapp.check, "sms": sms.check}[provider]
        result = await checker(acc)
        acc.last_error = None
    except ChannelError as exc:
        channels.failed(acc, str(exc))
        result = {"ok": False, "error": str(exc)}
    await session.commit()
    return result


# ------------------------------------------------------------------ webhooks (public, verified)
async def _body(request: Request) -> bytes:
    body = await request.body()
    if len(body) > MAX_BODY:
        raise AppError("Payload too large", code="bad_request")
    return body


@router.post("/amocrm/webhook/{token}")
async def amocrm_webhook(token: str, request: Request, session: AsyncSession = Depends(get_session)) -> dict:
    acc = await channels.account(session, "amocrm", lock=True)
    if not acc.enabled or not hmac.compare_digest(token.encode(), acc.webhook_token.encode()):
        raise NotFound("Not found", code="not_found")  # never tell a stranger the URL exists
    await _body(request)
    form = amocrm.parse_form(list((await request.form()).multi_items()))
    try:
        result = await amocrm.handle(session, acc, form)
    except ChannelError as exc:
        channels.failed(acc, str(exc))
        await session.commit()
        raise AuthError(str(exc), code="wrong_account") from exc
    channels.seen_event(acc)
    await session.commit()
    return {"ok": True, **result}


@router.get("/meta/webhook", response_class=PlainTextResponse)
async def meta_verify(mode: str = Query("", alias="hub.mode"), token: str = Query("", alias="hub.verify_token"),
                      challenge: str = Query("", alias="hub.challenge", max_length=200),
                      session: AsyncSession = Depends(get_session)) -> str:
    """Meta confirms the subscription: echo the challenge only for our verify token."""
    acc = await channels.account(session, "meta")
    await session.commit()
    if mode != "subscribe" or not token or not hmac.compare_digest(token.encode(), acc.webhook_token.encode()):
        raise AuthError("Verification failed", code="invalid_token")
    return challenge


@router.post("/meta/webhook")
async def meta_webhook(request: Request, session: AsyncSession = Depends(get_session)) -> dict:
    acc = await channels.account(session, "meta", lock=True)
    body = await _body(request)
    if not acc.enabled:
        raise NotFound("Not found", code="not_found")
    if not meta.valid_signature(channels.keys(acc).get("app_secret"), body, request.headers.get("X-Hub-Signature-256")):
        raise AuthError("Bad signature", code="invalid_signature")
    try:
        payload = json.loads(body)
    except ValueError as exc:
        raise AppError("Body is not JSON", code="bad_request") from exc
    if not isinstance(payload, dict):
        raise AppError("Body must be an object", code="bad_request")
    try:
        result = await meta.handle(session, acc, payload)
    except ChannelError as exc:  # answer 200 anyway: Meta would retry the same broken event for hours
        channels.failed(acc, str(exc))
        result = {"created": []}
    channels.seen_event(acc)
    await session.commit()
    return {"ok": True, **result}


# ------------------------------------------------------------------ OnlinePBX: calls
class CallIn(BaseModel):
    lead_id: int


class CallUnavailable(AppError):
    status_code = 409
    code = "call_unavailable"


@router.get("/onlinepbx/me")
async def onlinepbx_me(principal: Principal = Depends(get_principal),
                       session: AsyncSession = Depends(get_session)) -> dict:
    """Whether this person can call through OnlinePBX (on, and an extension is theirs)."""
    acc = await channels.account(session, "onlinepbx")
    await session.commit()
    ext = onlinepbx.extension_of(acc, principal.id) if acc.enabled else None
    return {"enabled": acc.enabled, "extension": ext}


@router.post("/onlinepbx/call")
async def onlinepbx_call(data: CallIn, principal: Principal = Depends(require("leads.view")),
                         session: AsyncSession = Depends(get_session)) -> dict:
    """Ring the caller's own extension; when picked up, OnlinePBX dials the lead's phone."""
    lead = await get_lead_scoped(session, principal, data.lead_id, "leads.view", lock=True)
    acc = await channels.account(session, "onlinepbx")
    if not acc.enabled:
        raise CallUnavailable("OnlinePBX is off", code="pbx_off")
    ext = onlinepbx.extension_of(acc, principal.id)
    if not ext:
        raise CallUnavailable("You have no OnlinePBX extension", code="no_extension")
    phone = onlinepbx.digits(lead.phone)
    if len(phone) < 7:
        raise CallUnavailable("The lead has no phone number", code="no_phone")
    try:
        await onlinepbx.call_now(acc, ext, phone)
    except ChannelError as exc:
        channels.failed(acc, str(exc))
        await session.commit()
        raise CallUnavailable(str(exc), code="pbx_failed", details={"message": str(exc)}) from exc
    add_event(session, lead, "call_started", principal.id, extension=ext, phone=phone, via="onlinepbx")
    record(session, actor_id=principal.id, action="lead.call", entity_type="lead", entity_id=str(lead.id),
           meta={"extension": ext})
    await session.commit()
    return {"ok": True, "extension": ext}


@router.post("/onlinepbx/webhook/{token}")
async def onlinepbx_webhook(token: str, request: Request, session: AsyncSession = Depends(get_session)) -> dict:
    acc = await channels.account(session, "onlinepbx", lock=True)
    secret = acc.webhook_token.encode()
    if not acc.enabled or not hmac.compare_digest(token.encode(), secret):
        raise NotFound("Not found", code="not_found")  # never tell a stranger the URL exists
    header = request.headers.get("X-Pbx-Token")
    if header is not None and not hmac.compare_digest(header.encode(), secret):
        raise AuthError("Bad token", code="invalid_token")
    body = await _body(request)
    if "json" in (request.headers.get("content-type") or ""):
        try:
            payload = json.loads(body or b"{}")
        except ValueError as exc:
            raise AppError("Body is not JSON", code="bad_request") from exc
    else:
        payload = dict((await request.form()).items())
    if not isinstance(payload, dict):
        raise AppError("Body must be an object", code="bad_request")
    try:
        result = await onlinepbx.handle(session, acc, payload)
    except ChannelError as exc:
        channels.failed(acc, str(exc))
        result = {"error": str(exc)}
    channels.seen_event(acc)
    await session.commit()
    return {"ok": True, **result}


# ------------------------------------------------------------------ WhatsApp
@router.get("/whatsapp/webhook", response_class=PlainTextResponse)
async def whatsapp_verify(mode: str = Query("", alias="hub.mode"), token: str = Query("", alias="hub.verify_token"),
                          challenge: str = Query("", alias="hub.challenge", max_length=200),
                          session: AsyncSession = Depends(get_session)) -> str:
    acc = await channels.account(session, "whatsapp")
    await session.commit()
    if mode != "subscribe" or not token or not hmac.compare_digest(token.encode(), acc.webhook_token.encode()):
        raise AuthError("Verification failed", code="invalid_token")
    return challenge


@router.post("/whatsapp/webhook")
async def whatsapp_webhook(request: Request, session: AsyncSession = Depends(get_session)) -> dict:
    acc = await channels.account(session, "whatsapp", lock=True)
    body = await _body(request)
    if not acc.enabled:
        raise NotFound("Not found", code="not_found")
    if not meta.valid_signature(channels.keys(acc).get("app_secret"), body, request.headers.get("X-Hub-Signature-256")):
        raise AuthError("Bad signature", code="invalid_signature")
    try:
        payload = json.loads(body)
    except ValueError as exc:
        raise AppError("Body is not JSON", code="bad_request") from exc
    if not isinstance(payload, dict):
        raise AppError("Body must be an object", code="bad_request")
    try:
        result = await whatsapp.handle(session, acc, payload)
    except ChannelError as exc:  # 200 anyway: Meta would retry the same broken event for hours
        channels.failed(acc, str(exc))
        result = {"created": []}
    channels.seen_event(acc)
    await session.commit()
    return {"ok": True, **result}


# ------------------------------------------------------------------ website form (public, open CORS)
@router.post("/webform/{token}")
async def webform_submit(token: str, request: Request, session: AsyncSession = Depends(get_session)):
    acc = await channels.account(session, "webform", lock=True)
    if not acc.enabled or not hmac.compare_digest(token.encode(), acc.webhook_token.encode()):
        raise NotFound("Not found", code="not_found")
    body = await _body(request)
    is_json = "json" in (request.headers.get("content-type") or "")
    if is_json:
        try:
            payload = json.loads(body or b"{}")
        except ValueError as exc:
            raise AppError("Body is not JSON", code="bad_request") from exc
    else:
        payload = dict((await request.form()).items())
    if not isinstance(payload, dict):
        raise AppError("Body must be an object", code="bad_request")
    result = await webform.handle(session, acc, payload)
    if result.get("error"):
        await session.rollback()
        raise BadConfig("Phone or email is required", code="phone_or_email_required")
    channels.seen_event(acc)
    await session.commit()
    redirect = (acc.config or {}).get("redirect_url")
    if redirect and not is_json:  # a plain HTML form: send the visitor to the thank-you page
        return RedirectResponse(redirect, status_code=303)
    return {"ok": True, **result}


# ------------------------------------------------------------------ SMS
class SmsIn(BaseModel):
    lead_id: int
    text: str = Field(min_length=1, max_length=1000)


@router.get("/sms/status")
async def sms_status(_: Principal = Depends(get_principal), session: AsyncSession = Depends(get_session)) -> dict:
    acc = await channels.account(session, "sms")
    await session.commit()
    return {"enabled": acc.enabled, "provider": sms.provider(acc) if acc.enabled else None}


@router.post("/sms/send")
async def sms_send(data: SmsIn, principal: Principal = Depends(require("leads.edit")),
                   session: AsyncSession = Depends(get_session)) -> dict:
    lead = await get_lead_scoped(session, principal, data.lead_id, "leads.edit", lock=True)
    acc = await channels.account(session, "sms")
    if not acc.enabled:
        raise CallUnavailable("SMS is off", code="sms_off")
    if len(sms.digits(lead.phone)) < 9:
        raise CallUnavailable("The lead has no phone number", code="no_phone")
    text = data.text.strip()
    try:
        sent = await sms.send(acc, lead.phone, text)
    except ChannelError as exc:
        channels.failed(acc, str(exc))
        await session.commit()
        raise CallUnavailable(str(exc), code="sms_failed", details={"message": str(exc)}) from exc
    add_event(session, lead, "sms", principal.id, text=text, phone=lead.phone, provider=sent["provider"], id=sent["id"])
    lead.last_touch_at = utcnow()
    record(session, actor_id=principal.id, action="lead.sms", entity_type="lead", entity_id=str(lead.id),
           meta={"provider": sent["provider"], "length": len(text)})
    await session.commit()
    return {"ok": True, **sent}
