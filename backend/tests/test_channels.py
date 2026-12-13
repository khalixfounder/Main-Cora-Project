"""amoCRM and Instagram (Meta) lead sources: keys, webhooks, leads, chats."""
import hashlib
import hmac
import json

import pytest

from app.core.secretbox import SecretBoxError, open_box, seal
from app.modules.integrations import channels

APP_SECRET = "meta-app-secret-123"


def test_secretbox_roundtrip_and_tamper():
    token = seal({"access_token": "abc"})
    assert "abc" not in token and open_box(token) == {"access_token": "abc"}
    broken = token[:-2] + ("A" if token[-2] != "A" else "B") + token[-1]
    with pytest.raises(SecretBoxError):
        open_box(broken)


@pytest.fixture
def graph(monkeypatch):
    """Fake amoCRM / Graph API: records calls, answers from a dict of url-suffix -> json."""
    calls: list = []
    answers: dict = {}

    async def get_json(url, params=None, headers=None):
        calls.append(("GET", url, params, headers))
        for suffix, data in answers.items():
            if url.endswith(suffix):
                return data
        raise channels.ChannelError("HTTP 404: not found")

    async def post_json(url, body, params=None, headers=None):
        calls.append(("POST", url, body, params))
        return {"recipient_id": "1", "message_id": f"m-{len(calls)}"}

    monkeypatch.setattr(channels, "get_json", get_json)
    monkeypatch.setattr(channels, "post_json", post_json)
    return calls, answers


async def test_amocrm_settings_keep_keys_secret(client, admin):
    _, h = admin
    r = await client.put("/integrations/channels/amocrm", json={"config": {"domain": "evil.example.com"}}, headers=h)
    assert r.status_code == 422
    r = await client.put("/integrations/channels/amocrm", json={
        "enabled": True, "config": {"domain": "https://Acme.amocrm.ru/leads"}, "secrets": {"access_token": "tok-SECRET"}}, headers=h)
    assert r.status_code == 200, r.text
    body = r.text
    assert "tok-SECRET" not in body
    view = r.json()
    assert view["config"]["domain"] == "acme.amocrm.ru" and view["secrets_set"] == {"access_token": True}
    assert view["webhook_path"].startswith("/api/v1/integrations/amocrm/webhook/")
    # "" keeps the key, null removes it
    assert (await client.put("/integrations/channels/amocrm", json={"secrets": {"access_token": ""}}, headers=h)).json()["secrets_set"]["access_token"]
    audit = (await client.get("/audit", headers=h)).text
    assert "tok-SECRET" not in audit


async def test_amocrm_webhook_creates_lead_once(client, admin, graph):
    _, h = admin
    calls, answers = graph
    view = (await client.put("/integrations/channels/amocrm", json={
        "enabled": True, "config": {"domain": "acme.amocrm.ru"}, "secrets": {"access_token": "tok"}}, headers=h)).json()
    url = view["webhook_path"].removeprefix("/api/v1")
    answers["/api/v4/leads/555"] = {"id": 555, "name": "Sayt orqali", "price": 1200, "status_id": 7,
                                    "_embedded": {"contacts": [{"id": 9, "is_main": True}]}}
    answers["/api/v4/contacts/9"] = {"name": "Rustam", "custom_fields_values": [
        {"field_code": "PHONE", "values": [{"value": "+992901112233"}]},
        {"field_code": "EMAIL", "values": [{"value": "r@x.tj"}]}]}
    form = {"leads[add][0][id]": "555", "leads[add][0][name]": "Sayt orqali", "account[subdomain]": "acme"}

    assert (await client.post("/integrations/amocrm/webhook/wrong-token", data=form)).status_code == 404
    r = await client.post(url, data=form)
    assert r.status_code == 200, r.text
    lead_id = r.json()["created"][0]
    lead = (await client.get(f"/leads/{lead_id}", headers=h)).json()
    assert lead["title"] == "Sayt orqali" and lead["phone"] == "+992901112233" and lead["source"] == "amocrm"
    assert calls[0][3] == {"Authorization": "Bearer tok"}
    assert (await client.post(url, data=form)).json()["created"] == []  # retried webhook
    r = await client.post(url, data={"leads[status][0][id]": "555", "leads[status][0][status_id]": "8"})
    assert r.json()["updated"] == [lead_id]
    # another account's webhook is refused
    assert (await client.post(url, data={**form, "account[subdomain]": "other"})).status_code == 401
    st = next(c for c in (await client.get("/integrations/channels", headers=h)).json() if c["provider"] == "amocrm")
    assert st["events_count"] == 3 and st["last_error"]


def _signed(payload: dict) -> tuple[bytes, dict]:
    body = json.dumps(payload).encode()
    sig = "sha256=" + hmac.new(APP_SECRET.encode(), body, hashlib.sha256).hexdigest()
    return body, {"X-Hub-Signature-256": sig, "Content-Type": "application/json"}


async def test_instagram_direct_comments_and_lead_ads(client, admin, graph):
    _, h = admin
    calls, answers = graph
    view = (await client.put("/integrations/channels/meta", json={
        "enabled": True, "config": {"page_id": "100", "ig_user_id": "200"},
        "secrets": {"app_secret": APP_SECRET, "page_token": "PT"}}, headers=h)).json()
    token = view["verify_token"]

    ok = await client.get("/integrations/meta/webhook", params={"hub.mode": "subscribe", "hub.verify_token": token, "hub.challenge": "42"})
    assert ok.status_code == 200 and ok.text == "42"
    bad = await client.get("/integrations/meta/webhook", params={"hub.mode": "subscribe", "hub.verify_token": "x", "hub.challenge": "42"})
    assert bad.status_code == 401

    answers["/777"] = {"name": "Dilnoza", "username": "dilnoza.shop"}
    dm = {"object": "instagram", "entry": [{"id": "200", "messaging": [
        {"sender": {"id": "777"}, "recipient": {"id": "200"}, "timestamp": 1765000000000,
         "message": {"mid": "mid-1", "text": "Narxi qancha?"}}]}]}
    body, headers = _signed(dm)
    assert (await client.post("/integrations/meta/webhook", content=body, headers={**headers, "X-Hub-Signature-256": "sha256=00"})).status_code == 401
    r = await client.post("/integrations/meta/webhook", content=body, headers=headers)
    assert r.status_code == 200, r.text
    lead_id = r.json()["created"][0]
    assert (await client.post("/integrations/meta/webhook", content=body, headers=headers)).json()["created"] == []
    lead = (await client.get(f"/leads/{lead_id}", headers=h)).json()
    assert lead["title"] == "Dilnoza" and lead["source"] == "instagram"

    chats = (await client.get("/chats", headers=h)).json()["items"]
    chat = next(c for c in chats if c["conversation_id"] == "ig:777")
    assert chat["channel"] == "instagram" and chat["last_text"] == "Narxi qancha?"

    r = await client.post("/chats/ig:777/send", json={"text": "Salom! 300 somoni"}, headers=h)
    assert r.status_code == 202 and r.json()["delivered"] is True
    post = [c for c in calls if c[0] == "POST"][-1]
    assert post[1].endswith("/100/messages") and post[2] == {"recipient": {"id": "777"}, "message": {"text": "Salom! 300 somoni"}}
    msgs = (await client.get("/chats/ig:777/messages", headers=h)).json()
    assert msgs[-1]["text"].endswith("Salom! 300 somoni") and msgs[-1]["author"] == "Abdurahmon"
    assert (await client.post("/chats/ig:777/files", files={"file": ("a.txt", b"x")}, headers=h)).status_code == 422

    comment = {"object": "instagram", "entry": [{"id": "200", "changes": [{"field": "comments", "value": {
        "id": "c-1", "text": "Narxi?", "from": {"id": "888", "username": "akmal"}, "media": {"id": "m1"}}}]}]}
    body, headers = _signed(comment)
    cid = (await client.post("/integrations/meta/webhook", content=body, headers=headers)).json()["created"][0]
    assert (await client.get(f"/leads/{cid}", headers=h)).json()["title"] == "@akmal"
    r = await client.post("/chats/igc:888/send", json={"text": "Direct'ga yozdik"}, headers=h)
    assert r.status_code == 202
    assert [c for c in calls if c[0] == "POST"][-1][2]["recipient"] == {"comment_id": "c-1"}

    answers["/L-9"] = {"platform": "ig", "form_id": "F1", "field_data": [
        {"name": "full_name", "values": ["Bahrom Aliev"]}, {"name": "phone_number", "values": ["+992935556677"]},
        {"name": "biznes_turi", "values": ["Do'kon"]}]}
    leadgen = {"object": "page", "entry": [{"id": "100", "changes": [{"field": "leadgen", "value": {"leadgen_id": "L-9", "form_id": "F1"}}]}]}
    body, headers = _signed(leadgen)
    gid = (await client.post("/integrations/meta/webhook", content=body, headers=headers)).json()["created"][0]
    g = (await client.get(f"/leads/{gid}", headers=h)).json()
    assert g["title"] == "Bahrom Aliev" and g["phone"] == "+992935556677" and g["source"] == "instagram"

    # switched off: Meta webhooks are ignored
    await client.put("/integrations/channels/meta", json={"enabled": False}, headers=h)
    assert (await client.post("/integrations/meta/webhook", content=body, headers=headers)).status_code == 404


async def test_channel_settings_need_permission(client, admin, sales):
    _, sh = sales
    assert (await client.get("/integrations/channels", headers=sh)).status_code == 403
    assert (await client.put("/integrations/channels/meta", json={"enabled": True}, headers=sh)).status_code == 403


async def test_channel_cannot_switch_on_without_keys(client, admin):
    _, h = admin
    r = await client.put("/integrations/channels/meta", json={"enabled": True}, headers=h)
    assert r.status_code == 422 and r.json()["error"]["code"] == "missing_keys"
    assert set(r.json()["error"]["details"]["fields"]) == {"app_secret", "page_token", "page_id"}
    # keys and the switch in one request
    r = await client.put("/integrations/channels/meta", headers=h, json={
        "enabled": True, "config": {"page_id": "123"}, "secrets": {"app_secret": "s1", "page_token": "t1"}})
    assert r.status_code == 200 and r.json()["enabled"] is True


# ------------------------------------------------------------------ OnlinePBX
@pytest.fixture
def pbx(monkeypatch):
    """Fake OnlinePBX API: auth.json hands out a session key, call/now.json is recorded."""
    from app.modules.integrations import onlinepbx
    onlinepbx._keys.clear()
    calls: list = []

    async def post_form(url, data, headers=None):
        calls.append((url, data, headers))
        if url.endswith("/auth.json"):
            if data.get("auth_key") != "pbx-KEY":
                return {"status": "0", "comment": "wrong key"}
            return {"status": "1", "data": {"key_id": "kid", "key": "ksecret"}}
        return {"status": "1", "data": {}}

    monkeypatch.setattr(channels, "post_form", post_form)
    return calls


async def _pbx_on(client, h, admin_id, **cfg):
    r = await client.put("/integrations/channels/onlinepbx", headers=h, json={
        "enabled": True, "secrets": {"api_key": "pbx-KEY"},
        "config": {"domain": "https://Acme.onpbx.ru/", "extensions": {str(admin_id): "101"}, **cfg}})
    assert r.status_code == 200, r.text
    return r.json()


async def test_onlinepbx_settings_and_click_to_call(client, admin, pbx):
    user, h = admin
    bad = await client.put("/integrations/channels/onlinepbx", headers=h, json={"config": {"domain": "evil.example.com"}})
    assert bad.status_code == 422
    view = await _pbx_on(client, h, user.id)
    assert "pbx-KEY" not in str(view) and view["config"]["domain"] == "acme.onpbx.ru"
    assert view["config"]["extensions"] == {str(user.id): "101"} and view["verify_token"]
    assert (await client.post("/integrations/channels/onlinepbx/test", headers=h)).json() == {"ok": True, "account": "acme.onpbx.ru"}
    assert (await client.get("/integrations/onlinepbx/me", headers=h)).json() == {"enabled": True, "extension": "101"}

    lead = (await client.post("/leads", headers=h, json={"title": "Avto zapchast", "phone": "+998 90 224 52 12"})).json()
    r = await client.post("/integrations/onlinepbx/call", headers=h, json={"lead_id": lead["id"]})
    assert r.status_code == 200, r.text
    url, data, headers = pbx[-1]
    assert url == "https://api.onlinepbx.ru/acme.onpbx.ru/call/now.json"
    assert data == {"from": "101", "to": "998902245212"} and headers["x-pbx-authentication"] == "kid:ksecret"
    events = (await client.get(f"/leads/{lead['id']}/events", headers=h)).json()
    assert any(e["type"] == "call_started" for e in events)


async def test_onlinepbx_call_needs_an_extension(client, admin, sales, pbx):
    user, h = admin
    await _pbx_on(client, h, user.id)
    _, sh = sales
    lead = (await client.post("/leads", headers=sh, json={"title": "X", "phone": "+998901112233"})).json()
    r = await client.post("/integrations/onlinepbx/call", headers=sh, json={"lead_id": lead["id"]})
    assert r.status_code == 409 and r.json()["error"]["code"] == "no_extension"


async def test_onlinepbx_webhook_logs_calls_and_missed_ones(client, admin, pbx):
    user, h = admin
    view = await _pbx_on(client, h, user.id)
    url = view["webhook_path"].removeprefix("/api/v1")
    lead = (await client.post("/leads", headers=h, json={"title": "Jalyuzi", "phone": "+998 90 606 43 23"})).json()

    assert (await client.post("/integrations/onlinepbx/webhook/wrong", json={})).status_code == 404
    assert (await client.post(url, json={"event": "call_end"}, headers={"X-Pbx-Token": "nope"})).status_code == 401

    answered = {"event": "call_end", "uuid": "u-1", "direction": "outbound", "caller_number": "101",
                "callee_number": "998906064323", "billsec": "42", "duration": "50",
                "record_url": "https://records.onpbx.ru/u-1.mp3"}
    r = await client.post(url, json=answered, headers={"X-Pbx-Token": view["verify_token"]})
    assert r.status_code == 200 and r.json()["lead_id"] == lead["id"], r.text
    assert (await client.post(url, json=answered)).json()["duplicate"] is True  # retried webhook: once only
    call = next(e for e in (await client.get(f"/leads/{lead['id']}/events", headers=h)).json() if e["type"] == "call")
    assert call["payload"]["answered"] is True and call["payload"]["talk"] == 42 and call["actor_id"] == user.id
    assert call["payload"]["record"] == "https://records.onpbx.ru/u-1.mp3"

    # a missed inbound call from a number Cora does not know: a new lead and a call-back task (form body)
    missed = {"event": "call_end", "uuid": "u-2", "direction": "inbound", "caller_number": "998911234567",
              "callee_number": "101", "billsec": "0"}
    r = await client.post(url, data=missed)
    assert r.status_code == 200 and r.json()["created"] is True, r.text
    new_id = r.json()["lead_id"]
    new = (await client.get(f"/leads/{new_id}", headers=h)).json()
    assert new["phone"] == "+998911234567" and new["source"] == "call"
    tasks = (await client.get("/tasks", headers=h, params={"lead_id": new_id})).text
    assert "Перезвонить" in tasks


# ------------------------------------------------------------------ WhatsApp
WA_SECRET = "wa-app-secret"


def _wa_signed(payload: dict) -> tuple[bytes, dict]:
    body = json.dumps(payload).encode()
    sig = "sha256=" + hmac.new(WA_SECRET.encode(), body, hashlib.sha256).hexdigest()
    return body, {"X-Hub-Signature-256": sig, "Content-Type": "application/json"}


async def test_whatsapp_message_makes_lead_and_chat_answer(client, admin, graph):
    _, h = admin
    calls, _ = graph
    view = (await client.put("/integrations/channels/whatsapp", headers=h, json={
        "enabled": True, "config": {"phone_number_id": "1055"},
        "secrets": {"access_token": "wa-TOKEN", "app_secret": WA_SECRET}})).json()
    assert "wa-TOKEN" not in str(view) and view["webhook_path"] == "/api/v1/integrations/whatsapp/webhook"
    ok = await client.get("/integrations/whatsapp/webhook", params={
        "hub.mode": "subscribe", "hub.verify_token": view["verify_token"], "hub.challenge": "42"})
    assert ok.text == "42"

    payload = {"object": "whatsapp_business_account", "entry": [{"changes": [{"field": "messages", "value": {
        "metadata": {"phone_number_id": "1055"},
        "contacts": [{"wa_id": "998901234567", "profile": {"name": "Dilshod"}}],
        "messages": [{"from": "998901234567", "id": "wamid.1", "timestamp": "1765400000", "type": "text",
                      "text": {"body": "Narxi qancha?"}}]}}]}]}
    body, headers = _wa_signed(payload)
    assert (await client.post("/integrations/whatsapp/webhook", content=body,
                              headers={**headers, "X-Hub-Signature-256": "sha256=bad"})).status_code == 401
    r = await client.post("/integrations/whatsapp/webhook", content=body, headers=headers)
    assert r.status_code == 200 and len(r.json()["created"]) == 1, r.text
    assert (await client.post("/integrations/whatsapp/webhook", content=body, headers=headers)).json()["created"] == []
    lead = (await client.get(f"/leads/{r.json()['created'][0]}", headers=h)).json()
    assert lead["title"] == "Dilshod" and lead["phone"] == "+998901234567" and lead["source"] == "whatsapp"

    msgs = (await client.get("/chats/wa:998901234567/messages", headers=h)).json()
    assert msgs[-1]["text"] == "Narxi qancha?"
    sent = await client.post("/chats/wa:998901234567/send", headers=h, json={"text": "Salom!"})
    assert sent.status_code == 202 and sent.json()["delivered"] is True, sent.text
    method, url, body_sent, _ = calls[-1]
    assert url.endswith("/1055/messages") and body_sent["to"] == "998901234567" and body_sent["text"]["body"] == "Salom!"


# ------------------------------------------------------------------ website form
async def test_webform_creates_lead_with_utm_and_open_cors(client, admin):
    _, h = admin
    view = (await client.put("/integrations/channels/webform", headers=h, json={"enabled": True})).json()
    url = view["webhook_path"].removeprefix("/api/v1")
    pre = await client.options(url, headers={"Origin": "https://shop.example.uz", "Access-Control-Request-Method": "POST"})
    assert pre.status_code == 204 and pre.headers["access-control-allow-origin"] == "*"

    r = await client.post(url, json={"Name": "Aziz", "Phone": "+998 90 777 66 55", "Comment": "Demo kerak",
                                     "utm_source": "instagram", "page": "https://cora.uz/narxlar"},
                          headers={"Origin": "https://shop.example.uz"})
    assert r.status_code == 200 and r.json()["created"] is True, r.text
    assert r.headers["access-control-allow-origin"] == "*"
    lead = (await client.get(f"/leads/{r.json()['lead_id']}", headers=h)).json()
    assert lead["phone"] == "+998907776655" and lead["source"] == "website" and lead["contact_name"] == "Aziz"
    notes = (await client.get(f"/leads/{lead['id']}/events", headers=h)).text
    assert "Demo kerak" in notes and "source=instagram" in notes
    # the same person again: the same lead, not a duplicate
    again = await client.post(url, data={"name": "Aziz", "phone": "998907776655"})
    assert again.json()["lead_id"] == lead["id"] and again.json()["created"] is False
    assert (await client.post(url, data={"name": "Bot", "_gotcha": "x", "phone": "998900000000"})).json()["lead_id"] is None
    assert (await client.post(url, data={"name": "No contact"})).status_code == 422
    assert (await client.post(url, data={"test": "test"})).status_code == 200  # Tilda's check
    assert (await client.post("/integrations/webform/wrong", data={"phone": "998901112233"})).status_code == 404

    await client.put("/integrations/channels/webform", headers=h, json={"config": {"redirect_url": "https://cora.uz/rahmat"}})
    red = await client.post(url, data={"phone": "998935554433"})
    assert red.status_code == 303 and red.headers["location"] == "https://cora.uz/rahmat"


# ------------------------------------------------------------------ SMS
@pytest.fixture
def sms_api(monkeypatch):
    from app.modules.integrations import sms
    sms._eskiz.clear()
    calls: list = []

    async def post_form(url, data, headers=None):
        calls.append(("POST", url, data, headers))
        if url.endswith("/auth/login"):
            return {"message": "token_generated", "data": {"token": "esk-tok"}}
        return {"id": "e-1", "status": "waiting", "message": "Waiting for SMS provider"}

    async def get_json(url, params=None, headers=None):
        calls.append(("GET", url, params, headers))
        if url.endswith("check_balance.php"):
            return {"balance": 120.5, "timestamp": "2026-12-11 10:00:00"}
        return {"status": "ok", "msg_id": "o-77", "txn_id": params["txn_id"]}

    monkeypatch.setattr(channels, "post_form", post_form)
    monkeypatch.setattr(channels, "get_json", get_json)
    return calls


async def test_sms_eskiz_and_osonsms(client, admin, sms_api):
    _, h = admin
    r = await client.put("/integrations/channels/sms", headers=h, json={"enabled": True, "config": {"provider": "osonsms"}})
    assert r.status_code == 422 and set(r.json()["error"]["details"]["fields"]) == {"api_token", "login", "sender"}
    r = await client.put("/integrations/channels/sms", headers=h, json={
        "enabled": True, "config": {"provider": "eskiz", "email": "me@cora.uz", "sender": "4546"},
        "secrets": {"password": "esk-PASS"}})
    assert r.status_code == 200 and "esk-PASS" not in r.text, r.text
    assert (await client.get("/integrations/sms/status", headers=h)).json() == {"enabled": True, "provider": "eskiz"}

    lead = (await client.post("/leads", headers=h, json={"title": "Dush", "phone": "+998 97 920 50 19"})).json()
    r = await client.post("/integrations/sms/send", headers=h, json={"lead_id": lead["id"], "text": "Assalomu alaykum!"})
    assert r.status_code == 200 and r.json()["provider"] == "eskiz", r.text
    _, url, data, headers = sms_api[-1]
    assert url.endswith("/message/sms/send") and data["mobile_phone"] == "998979205019"
    assert headers["Authorization"] == "Bearer esk-tok"

    await client.put("/integrations/channels/sms", headers=h, json={
        "config": {"provider": "osonsms", "login": "cora", "sender": "CORA"}, "secrets": {"api_token": "oson-TOK"}})
    assert (await client.post("/integrations/channels/sms/test", headers=h)).json()["balance"] == 120.5
    r = await client.post("/integrations/sms/send", headers=h, json={"lead_id": lead["id"], "text": "Salom"})
    assert r.json() == {"ok": True, "id": "o-77", "provider": "osonsms"}
    method, url, params, headers = sms_api[-1]
    assert url == "https://api.osonsms.com/sendsms_v1.php" and params["phone_number"] == "998979205019"
    assert params["from"] == "CORA" and params["login"] == "cora" and headers["Authorization"] == "Bearer oson-TOK"
    events = (await client.get(f"/leads/{lead['id']}/events", headers=h)).json()
    assert sum(e["type"] == "sms" for e in events) == 2
