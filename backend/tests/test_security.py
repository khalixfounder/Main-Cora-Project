"""Sign-in security: lockouts, Telegram login codes, device sessions, password rules."""
from sqlalchemy import select

from app.core.db import SessionLocal
from app.modules.auth import security as sec
from app.modules.integrations.models import BotCommand
from tests.conftest import PASSWORD, create_user, login
from tests.test_bot_commands import pull
from tests.test_bot_support import set_tg


async def _code_sent() -> str:
    async with SessionLocal() as s:
        cmd = await s.scalar(select(BotCommand).where(BotCommand.action == "staff_dm").order_by(BotCommand.id.desc()))
    import re
    return re.search(r"\b(\d{6})\b", cmd.payload["text"]).group(1)


async def test_lockout_after_bad_passwords_and_unlock(client, admin):
    _, h = admin
    await create_user("Ali", "ali@cora.uz", roles=["sales"])
    for _ in range(5):
        r = await client.post("/auth/login", json={"login": "ali@cora.uz", "password": "wrong"})
        assert r.status_code == 401
    r = await client.post("/auth/login", json={"login": "ali@cora.uz", "password": PASSWORD})
    assert r.status_code == 429 and r.json()["error"]["details"]["retry_after"] > 0
    ov = (await client.get("/security/overview", headers=h)).json()
    assert ov["locked"][0]["login"] == "ali@cora.uz" and ov["stats"]["failed_24h"] >= 5
    assert (await client.post("/security/unlock", json={"login": "ali@cora.uz"}, headers=h)).status_code == 200
    assert (await client.post("/auth/login", json={"login": "ali@cora.uz", "password": PASSWORD})).status_code == 200


async def test_telegram_code_for_admins(client, admin):
    boss, h = admin
    await set_tg(boss.id, 555)
    assert (await client.put("/settings/twofa_mode", json={"value": "admins"}, headers=h)).status_code == 200
    seller = await create_user("Sotuvchi", "s@cora.uz", roles=["sales"])
    await set_tg(seller.id, 556)
    # a seller is not an admin: no code
    assert (await client.post("/auth/login", json={"login": "s@cora.uz", "password": PASSWORD})).json()["access_token"]

    r = (await client.post("/auth/login", json={"login": "owner@cora.uz", "password": PASSWORD})).json()
    assert r["access_token"] is None and r["twofa"]["via"] == "telegram" and r["twofa"]["hint"].endswith("555")
    code = await _code_sent()
    sent = (await pull(client))[-1]
    assert sent["action"] == "staff_dm" and sent["payload"]["tg_id"] == 555
    bad = await client.post("/auth/login/2fa", json={"challenge": r["twofa"]["challenge"], "code": "000000" if code != "000000" else "111111"})
    assert bad.status_code == 401 and bad.json()["error"]["details"]["attempts_left"] == 4
    ok = await client.post("/auth/login/2fa", json={"challenge": r["twofa"]["challenge"], "code": code})
    assert ok.status_code == 200 and ok.json()["access_token"]
    again = await client.post("/auth/login/2fa", json={"challenge": r["twofa"]["challenge"], "code": code})
    assert again.status_code == 401  # a code works once
    me = (await client.get("/auth/security", headers={"Authorization": f"Bearer {ok.json()['access_token']}"})).json()
    assert me["twofa_active"] and me["twofa_forced"] and any(x["twofa"] for x in me["sessions"])


async def test_sessions_end_at_once(client, admin):
    _, h1 = admin
    h2 = await login(client, "owner@cora.uz")
    mine = (await client.get("/auth/security", headers=h1)).json()
    assert len(mine["sessions"]) == 2 and sum(x["current"] for x in mine["sessions"]) == 1
    other = next(x for x in mine["sessions"] if not x["current"])
    assert (await client.delete(f"/auth/sessions/{other['id']}", headers=h1)).status_code == 204
    r = await client.get("/auth/me", headers=h2)
    assert r.status_code == 401 and r.json()["error"]["code"] == "session_revoked"
    assert (await client.get("/auth/me", headers=h1)).status_code == 200


async def test_password_rules_and_change(client, admin):
    _, h = admin
    weak = await client.post("/users", json={"full_name": "Vali", "email": "vali@cora.uz", "password": "abcdefgh"}, headers=h)
    assert weak.status_code == 422 and weak.json()["error"]["code"] == "weak_password"
    ok = await client.post("/users", json={"full_name": "Vali", "email": "vali@cora.uz", "password": "Kassa2026yil"}, headers=h)
    assert ok.status_code == 201, ok.text
    r = await client.post("/auth/login", json={"login": "vali@cora.uz", "password": "Kassa2026yil"})
    hv = {"Authorization": f"Bearer {r.json()['access_token']}"}
    other = await client.post("/auth/login", json={"login": "vali@cora.uz", "password": "Kassa2026yil"})
    ho = {"Authorization": f"Bearer {other.json()['access_token']}"}
    assert (await client.post("/auth/password", json={"current_password": "x", "new_password": "Yangi2026parol"}, headers=hv)).status_code == 401
    r = await client.post("/auth/password", json={"current_password": "Kassa2026yil", "new_password": "Yangi2026parol"}, headers=hv)
    assert r.status_code == 200 and r.json()["sessions_ended"] == 1
    assert (await client.get("/auth/me", headers=ho)).status_code == 401
    assert (await client.get("/auth/me", headers=hv)).status_code == 200


async def test_new_device_alert(client, admin):
    await create_user("Ali", "ali@cora.uz", roles=["sales"])
    await client.post("/auth/login", json={"login": "ali@cora.uz", "password": PASSWORD}, headers={"User-Agent": "Chrome/1 Mac OS X"})
    r = await client.post("/auth/login", json={"login": "ali@cora.uz", "password": PASSWORD},
                          headers={"User-Agent": "Mozilla Firefox/2 Android"})
    h = {"Authorization": f"Bearer {r.json()['access_token']}"}
    notes = (await client.get("/notifications", headers=h)).json()
    items = notes["items"] if isinstance(notes, dict) else notes
    assert any(n["type"] == "security.new_device" for n in items)
    assert sec.device_name("Mozilla Firefox/2 Android") == "Firefox · Android"


async def test_forgot_password_by_telegram_code(client, admin):
    user = await create_user("Ali", "ali@cora.uz", roles=["sales"])
    await set_tg(user.id, 777)
    h_old = await login(client, "ali@cora.uz")
    # an unknown login gets the same kind of answer: nothing to learn from the form
    ghost = await client.post("/auth/password/forgot", json={"login": "nobody@cora.uz"})
    assert ghost.status_code == 200 and set(ghost.json()) == {"challenge", "via", "expires_at"}
    assert (await client.post("/auth/password/forgot/verify",
                              json={"challenge": ghost.json()["challenge"], "code": "123456"})).status_code == 401

    r = (await client.post("/auth/password/forgot", json={"login": "ALI@cora.uz"})).json()
    code = await _code_sent()
    async with SessionLocal() as s:
        cmd = await s.scalar(select(BotCommand).where(BotCommand.action == "staff_dm").order_by(BotCommand.id.desc()))
    assert cmd.payload["tg_id"] == 777
    # a reset code never signs anyone in, a login challenge never resets a password
    assert (await client.post("/auth/login/2fa", json={"challenge": r["challenge"], "code": code})).status_code == 401
    wrong = "000000" if code != "000000" else "111111"
    bad = await client.post("/auth/password/forgot/verify", json={"challenge": r["challenge"], "code": wrong})
    assert bad.status_code == 401 and bad.json()["error"]["code"] == "invalid_code"
    ok = (await client.post("/auth/password/forgot/verify", json={"challenge": r["challenge"], "code": code})).json()
    token = ok["reset_token"]
    # the code is spent once accepted
    assert (await client.post("/auth/password/forgot/verify",
                              json={"challenge": r["challenge"], "code": code})).status_code == 401
    weak = await client.post("/auth/password/reset", json={"challenge": r["challenge"], "reset_token": token,
                                                           "new_password": "abcdefgh"})
    assert weak.status_code == 422 and weak.json()["error"]["code"] == "weak_password"
    forged = await client.post("/auth/password/reset", json={"challenge": r["challenge"], "reset_token": "x" * 43,
                                                             "new_password": "Yangi2026parol"})
    assert forged.status_code == 401
    done = await client.post("/auth/password/reset", json={"challenge": r["challenge"], "reset_token": token,
                                                           "new_password": "Yangi2026parol"})
    assert done.status_code == 200, done.text
    assert (await client.post("/auth/password/reset", json={"challenge": r["challenge"], "reset_token": token,
                                                            "new_password": "Boshqa2026parol"})).status_code == 401
    # old devices are out, the old password is dead, the new one works, Telegram was told
    assert (await client.get("/auth/me", headers=h_old)).status_code == 401
    assert (await client.post("/auth/login", json={"login": "ali@cora.uz", "password": PASSWORD})).status_code == 401
    assert (await client.post("/auth/login", json={"login": "ali@cora.uz", "password": "Yangi2026parol"})).status_code == 200
    async with SessionLocal() as s:
        last = await s.scalar(select(BotCommand).where(BotCommand.action == "staff_dm").order_by(BotCommand.id.desc()))
    assert "✅" in last.payload["text"] or "⚠️" in last.payload["text"]


async def test_forgot_password_is_rate_limited(client, admin):
    user = await create_user("Ali", "ali@cora.uz", roles=["sales"])
    await set_tg(user.id, 778)
    for _ in range(sec.RESET_PER_LOGIN):
        assert (await client.post("/auth/password/forgot", json={"login": "ali@cora.uz"})).status_code == 200
    r = await client.post("/auth/password/forgot", json={"login": "ali@cora.uz"})
    assert r.status_code == 429 and r.json()["error"]["details"]["retry_after"] > 0
    # brute-forcing a code dies after a few tries
    async with SessionLocal() as s:
        from app.modules.auth.models import LoginChallenge
        ch = await s.scalar(select(LoginChallenge).where(LoginChallenge.purpose == "reset")
                            .order_by(LoginChallenge.sent_at.desc()))
    code = await _code_sent()
    wrong = "000000" if code != "000000" else "111111"
    for _ in range(sec.CODE_ATTEMPTS):
        await client.post("/auth/password/forgot/verify", json={"challenge": ch.id, "code": wrong})
    assert (await client.post("/auth/password/forgot/verify", json={"challenge": ch.id, "code": code})).status_code == 401
