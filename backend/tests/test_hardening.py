"""Hardening: the login code is enforced through the Cora bot, insiders can't raise their own rights,
the audit journal can't be rewritten, every endpoint needs a login, responses carry security headers."""
import hashlib
import hmac
import json
import re
import time

import pytest
from sqlalchemy import select, text

from app.core.db import SessionLocal, engine
from app.main import app
from app.modules.audit.immutable import CREATE, DROP
from app.modules.notifications.models import Notification
from tests.conftest import PASSWORD, create_user, login
from tests.test_bot_commands import SECRET
from tests.test_bot_support import set_tg
from tests.test_security import _code_sent


async def staff_link(client, data, secret=SECRET):
    body = json.dumps({**data, "ts": time.time()}).encode()
    sig = "sha256=" + hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()
    return await client.post("/integrations/bot/staff-link", content=body,
                             headers={"Content-Type": "application/json", "X-Cora-Signature": sig})


async def test_code_policy_forces_linking_telegram_through_the_bot(client, admin):
    boss, h = admin
    # the admin can't switch the code on before linking a Telegram of their own
    r = await client.put("/settings/twofa_mode", json={"value": "all"}, headers=h)
    assert r.status_code == 422 and r.json()["error"]["code"] == "telegram_required"
    await set_tg(boss.id, 900)
    assert (await client.put("/settings/twofa_mode", json={"value": "all"}, headers=h)).status_code == 200

    await create_user("Sotuvchi", "s@cora.uz", roles=["sales"])
    hs = await login(client, "s@cora.uz")  # no Telegram yet: signed in, but only to link it
    me = (await client.get("/auth/me", headers=hs)).json()
    assert me["security_warning"] == "link_telegram"
    blocked = await client.get("/leads", headers=hs)
    assert blocked.status_code == 403 and blocked.json()["error"]["code"] == "telegram_required"

    link = (await client.post("/auth/telegram/link", headers=hs)).json()
    assert link["url"].startswith("https://t.me/Cora_tj_bot?start=link_")
    token = link["url"].split("start=link_")[1]
    assert len(token) <= 64 - len("link_")  # Telegram's start parameter limit
    assert (await client.get("/auth/telegram/link/status", headers=hs)).json()["linked"] is False

    # a forged request from anyone but the bot is refused
    assert (await staff_link(client, {"token": token, "tg_id": 777}, secret="wrong")).status_code == 401
    # someone else's Telegram can't be taken
    assert (await staff_link(client, {"token": token, "tg_id": 900})).json() == {"ok": False, "error": "taken", "lang": "uz"}
    ok = (await staff_link(client, {"token": token, "tg_id": 777, "username": "sotuvchi"})).json()
    assert ok["ok"] and "Sotuvchi" in ok["text"]
    # the link works once
    assert (await staff_link(client, {"token": token, "tg_id": 778})).json()["error"] == "expired"
    assert (await client.get("/auth/telegram/link/status", headers=hs)).json()["linked"] is True
    assert (await client.get("/leads", headers=hs)).status_code == 200
    # a linked account can't move its Telegram by itself
    r = await client.post("/auth/telegram/link", headers=hs)
    assert r.status_code == 409 and r.json()["error"]["code"] == "telegram_linked"
    # the superadmin heard about it
    async with SessionLocal() as s:
        types = set(await s.scalars(select(Notification.type).where(Notification.user_id == boss.id)))
    assert "security.telegram_linked" in types

    # from now on the password alone is not enough
    r = (await client.post("/auth/login", json={"login": "s@cora.uz", "password": PASSWORD})).json()
    assert r["access_token"] is None and r["twofa"]["hint"].endswith("777")
    code = await _code_sent()
    ok = await client.post("/auth/login/2fa", json={"challenge": r["twofa"]["challenge"], "code": code})
    assert ok.status_code == 200 and ok.json()["access_token"]


async def test_insiders_cannot_raise_their_own_rights(client, admin):
    boss, h = admin
    mgr = await create_user("Kadrlar", "hr@cora.uz", grants={"roles.manage": "all", "users.manage": "all",
                                                             "users.view": "all"})
    hm = await login(client, "hr@cora.uz")
    roles = (await client.get("/roles", headers=h)).json()
    admin_role = next(r for r in roles if r["code"] == "admin")
    own_role = next(r for r in roles if r["code"] == f"custom_{mgr.id}")

    r = await client.put(f"/users/{mgr.id}/roles", json={"role_ids": [admin_role["id"]]}, headers=hm)
    assert r.status_code == 403 and r.json()["error"]["code"] == "self_roles"
    r = await client.put(f"/roles/{own_role['id']}/permissions", json=[{"code": "settings.manage", "scope": "all"}],
                         headers=hm)
    assert r.status_code == 403 and r.json()["error"]["code"] == "own_role"
    assert (await client.delete(f"/roles/{own_role['id']}?force=true", headers=hm)).status_code == 403
    assert (await client.put(f"/users/{boss.id}/roles", json={"role_ids": []}, headers=hm)).status_code == 403

    # changing someone else is allowed, and every superadmin is told
    seller = await create_user("Sotuvchi", "s@cora.uz", roles=["sales"])
    assert (await client.put(f"/users/{seller.id}/roles", json={"role_ids": [admin_role["id"]]}, headers=hm)).status_code == 200
    r = await client.patch(f"/users/{seller.id}", json={"password": "Boshqa2026parol!"}, headers=hm)
    assert r.status_code == 200, r.text
    async with SessionLocal() as s:
        types = set(await s.scalars(select(Notification.type).where(Notification.user_id == boss.id)))
    assert {"security.roles_changed", "security.password_reset"} <= types


async def test_admin_moving_a_telegram_ends_that_persons_sessions(client, admin):
    _, h = admin
    seller = await create_user("Sotuvchi", "s@cora.uz", roles=["sales"])
    await set_tg(seller.id, 301)
    hs = await login(client, "s@cora.uz")
    other = await create_user("Boshqa", "b@cora.uz", roles=["sales"])
    await set_tg(other.id, 302)
    r = await client.patch(f"/users/{seller.id}", json={"tg_id": 302}, headers=h)
    assert r.status_code == 409 and r.json()["error"]["code"] == "telegram_taken"
    assert (await client.patch(f"/users/{seller.id}", json={"tg_id": 303}, headers=h)).status_code == 200
    r = await client.get("/auth/me", headers=hs)
    assert r.status_code == 401 and r.json()["error"]["code"] == "session_revoked"


async def test_audit_journal_is_append_only(client, admin):
    async with engine.begin() as conn:
        for sql in CREATE:
            await conn.execute(text(sql))
    try:
        async with engine.begin() as conn:
            row = (await conn.execute(text("SELECT id FROM audit_log ORDER BY id LIMIT 1"))).scalar()
        assert row is not None
        for sql in (f"UPDATE audit_log SET action='x' WHERE id={row}", f"DELETE FROM audit_log WHERE id={row}",
                    "TRUNCATE audit_log"):
            with pytest.raises(Exception, match="append-only"):
                async with engine.begin() as conn:
                    await conn.execute(text(sql))
        async with engine.begin() as conn:  # a deleted user's rows keep everything but the author
            await conn.execute(text(f"UPDATE audit_log SET actor_id=NULL WHERE id={row}"))
    finally:
        async with engine.begin() as conn:
            for sql in DROP:
                await conn.execute(text(sql))


async def test_security_headers(client):
    r = await client.get("/auth/me")
    assert r.status_code == 401
    for k in ("x-content-type-options", "x-frame-options", "content-security-policy", "referrer-policy"):
        assert k in r.headers
    assert r.headers["cache-control"] == "no-store"


PUBLIC = {
    ("POST", "/api/v1/auth/login"), ("POST", "/api/v1/auth/login/2fa"), ("POST", "/api/v1/auth/login/2fa/resend"),
    ("POST", "/api/v1/auth/refresh"), ("POST", "/api/v1/auth/logout"), ("POST", "/api/v1/auth/password/forgot"),
    ("POST", "/api/v1/auth/password/forgot/verify"), ("POST", "/api/v1/auth/password/reset"),
    ("GET", "/api/v1/auth/options"), ("POST", "/api/v1/auth/google"),
}


async def test_every_endpoint_needs_a_login(client):
    """Without a token nothing answers with data: 401, or a refused signature for the bot and channel webhooks."""
    leaks = []
    for route in app.routes:
        path, methods = getattr(route, "path", ""), getattr(route, "methods", None) or set()
        if not path.startswith("/api/v1/"):
            continue
        for m in methods - {"HEAD", "OPTIONS"}:
            if (m, path) in PUBLIC:
                continue
            url = re.sub(r"\{[^}]+\}", "1", path).replace("/api/v1", "", 1)
            if path.endswith("/files/{key}"):  # a signed link instead of a login
                url += "?exp=1&sig=forged"
            r = await client.request(m, url, content=b"{}", headers={"Content-Type": "application/json"})
            if path.startswith("/api/v1/paylinks/payme") or path.startswith("/api/v1/paylinks/click/"):
                # Payme / Click answer 200 by their protocol; without their key / signature it is a refusal
                body = r.json()
                refused = (body.get("error") or {}).get("code") == -32504 if "payme" in path else body.get("error", 0) < 0
                if not refused:
                    leaks.append((m, path, body))
                continue
            # webhooks: refused signature, or not switched on (404); the site form: unknown token (404)
            hook = "/webhook" in path or path.startswith("/api/v1/integrations/webform/")
            if r.status_code not in (401, 403, 503) and not (r.status_code in (400, 404, 422) and hook):
                leaks.append((m, path, r.status_code))
    assert not leaks, leaks


def test_forged_forwarded_for_is_ignored():
    from app.core.middleware import client_ip

    # one proxy (nginx) appends the real address; whatever the client wrote before it doesn't count
    assert client_ip("6.6.6.6, 203.0.113.7", "10.0.0.2") == "203.0.113.7"
    assert client_ip("203.0.113.7", "10.0.0.2") == "203.0.113.7"
    assert client_ip(None, "10.0.0.2") == "10.0.0.2"


async def test_rate_limit_answers_429():
    from app.core.middleware import RateLimit

    sent = []

    async def ok_app(scope, receive, send):
        await send({"type": "http.response.start", "status": 200, "headers": []})
        await send({"type": "http.response.body", "body": b"{}"})

    async def send(m):
        sent.append(m)

    rl = RateLimit(ok_app, per_minute=12)  # anonymous: a quarter, 3 a minute
    scope = {"type": "http", "path": "/api/v1/leads", "headers": [], "client": ("1.2.3.4", 1)}
    for _ in range(4):
        await rl(scope, None, send)
    statuses = [m["status"] for m in sent if m["type"] == "http.response.start"]
    assert statuses == [200, 200, 200, 429]


async def test_the_main_superadmin_from_env_is_restored_on_start(monkeypatch):
    """The owner's account named in .env stays a working superadmin, whatever happened to it in the app."""
    from app.bootstrap import seed_superadmin
    from app.core.config import get_settings
    from app.core.db import SessionLocal
    from tests.conftest import create_user

    u = await create_user("Owner", "main-owner@cora.uz")
    s = get_settings()
    monkeypatch.setattr(s, "superadmin_email", "main-owner@cora.uz")
    monkeypatch.setattr(s, "superadmin_password", "x" * 12)
    async with SessionLocal() as session:
        row = await session.get(type(u), u.id)
        row.is_active, row.is_superadmin = False, False
        await session.commit()
        await seed_superadmin(session)
        await session.commit()
        await session.refresh(row)
        assert row.is_superadmin and row.is_active
