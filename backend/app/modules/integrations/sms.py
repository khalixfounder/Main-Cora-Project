"""SMS to a customer through Eskiz.uz (Uzbekistan) or OsonSMS (Tajikistan).

OsonSMS (API v1, osonsms.com/docs/sms-api-documentation.pdf): GET https://api.osonsms.com/sendsms_v1.php
with `Authorization: Bearer <token>` and from, phone_number, msg, login, txn_id (unique per message);
the balance is check_balance.php with login, txn_id.
Eskiz: POST notify.eskiz.uz/api/auth/login (email, password) gives a bearer token; messages go to
/api/message/sms/send (mobile_phone, message, from). Eskiz sends only texts it has approved as templates.
"""

import re
import time
import uuid

from app.modules.integrations import channels
from app.modules.integrations.channels import ChannelError
from app.modules.integrations.models import IntegrationAccount

ESKIZ = "https://notify.eskiz.uz/api"
OSON = "https://api.osonsms.com"
PROVIDERS = ("eskiz", "osonsms")
TOKEN_TTL = 20 * 24 * 3600  # an Eskiz token lives 30 days
# per process: (email, password) -> (token, fetched at)
_eskiz: dict[tuple[str, str], tuple[str, float]] = {}

# what switching on needs, per provider: (config fields, secret fields)
REQUIRED = {"eskiz": (("email",), ("password",)), "osonsms": (("login", "sender"), ("api_token",))}


def provider(acc: IntegrationAccount) -> str:
    p = (acc.config or {}).get("provider")
    return p if p in PROVIDERS else "eskiz"


def digits(value) -> str:
    return re.sub(r"\D", "", str(value or ""))


async def _eskiz_token(acc: IntegrationAccount, *, fresh: bool = False) -> str:
    email = (acc.config or {}).get("email")
    password = channels.keys(acc).get("password")
    if not email or not password:
        raise ChannelError("Eskiz email or password is not set")
    cached = _eskiz.get((email, password))
    if cached and not fresh and time.time() - cached[1] < TOKEN_TTL:
        return cached[0]
    data = await channels.post_form(f"{ESKIZ}/auth/login", {"email": email, "password": password})
    token = (data.get("data") or {}).get("token") if isinstance(data.get("data"), dict) else None
    if not token:
        raise ChannelError(f"Eskiz refused the login: {data.get('message') or 'no token'}")
    _eskiz[(email, password)] = (token, time.time())
    return token


def _oson_auth(acc: IntegrationAccount) -> tuple[str, dict]:
    login = (acc.config or {}).get("login")
    token = channels.keys(acc).get("api_token")
    if not login or not token:
        raise ChannelError("OsonSMS login or token is not set")
    return login, {"Authorization": f"Bearer {token}"}


def _oson_error(data: dict) -> None:
    err = data.get("error")
    if isinstance(err, dict):
        raise ChannelError(f"OsonSMS {err.get('code', '')}: {err.get('msg') or err.get('message') or 'error'}"[:200])


async def check(acc: IntegrationAccount) -> dict:
    if provider(acc) == "osonsms":
        login, headers = _oson_auth(acc)
        data = await channels.get_json(f"{OSON}/check_balance.php", {"login": login, "txn_id": uuid.uuid4().hex},
                                       headers=headers)
        _oson_error(data)
        return {"ok": True, "account": login, "balance": data.get("balance")}
    await _eskiz_token(acc, fresh=True)
    return {"ok": True, "account": (acc.config or {}).get("email")}


async def send(acc: IntegrationAccount, phone: str, text: str) -> dict:
    """Send one SMS; returns the provider's message id."""
    number = digits(phone)
    if len(number) < 9:
        raise ChannelError("The phone number is too short")
    sender = str((acc.config or {}).get("sender") or "").strip()
    if provider(acc) == "osonsms":
        login, headers = _oson_auth(acc)
        txn = uuid.uuid4().hex
        data = await channels.get_json(f"{OSON}/sendsms_v1.php", {
            "from": sender, "phone_number": number, "msg": text, "login": login, "txn_id": txn}, headers=headers)
        _oson_error(data)
        return {"id": str(data.get("msg_id") or txn), "provider": "osonsms"}
    form = {"mobile_phone": number, "message": text, "from": sender or "4546"}
    for attempt in (0, 1):
        token = await _eskiz_token(acc, fresh=attempt == 1)
        try:
            data = await channels.post_form(f"{ESKIZ}/message/sms/send", form,
                                            headers={"Authorization": f"Bearer {token}"})
        except ChannelError as exc:
            if attempt == 0 and "401" in str(exc):
                continue  # the token expired: log in again once
            raise
        if str(data.get("status", "")).lower() in ("error", "failed"):
            raise ChannelError(f"Eskiz: {data.get('message') or 'refused'}"[:200])
        return {"id": str(data.get("id") or ""), "provider": "eskiz"}
    raise ChannelError("Eskiz: refused")
