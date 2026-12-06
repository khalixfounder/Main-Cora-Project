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
