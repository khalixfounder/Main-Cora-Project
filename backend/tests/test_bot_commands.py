"""Hub -> bot -> customer: what people do here is queued for the bot, which pulls and acknowledges it."""
import hashlib
import hmac
import json
import time

from tests.test_bot_integration import SECRET, bot_payload, send
from tests.test_bot_support import support_payload


async def signed(client, path, data, secret=SECRET):
    body = json.dumps({**data, "ts": data.get("ts", time.time())}).encode()
    sig = "sha256=" + hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()
    return await client.post(f"/integrations/bot/commands/{path}", content=body,
                             headers={"Content-Type": "application/json", "X-Cora-Signature": sig})


async def pull(client):
    r = await signed(client, "pull", {})
    assert r.status_code == 200, r.text
    return r.json()["commands"]


async def test_ticket_buttons_become_bot_actions(client, admin):
    _, headers = admin
    tid = (await send(client, support_payload(conv=400))).json()["ticket_id"]
    await client.patch(f"/support/{tid}", json={"status": "in_progress"}, headers=headers)
    await client.patch(f"/support/{tid}", json={"status": "resolved"}, headers=headers)
    r = await client.post(f"/support/{tid}/send", json={"text": "Printerni almashtirdik"}, headers=headers)
    assert r.status_code == 202

    cmds = await pull(client)
    assert [(c["conversation_id"], c["action"], c["payload"].get("status")) for c in cmds] == [
        ("400", "status", "claim"), ("400", "status", "cont"), ("400", "send", None)]
    assert cmds[0]["payload"]["notify"] is True and cmds[0]["payload"]["manager"]["name"] == "Abdurahmon"
    assert cmds[2]["payload"]["text"] == "Printerni almashtirdik"
    assert await pull(client) == []  # handed out once

    r = await signed(client, "ack", {"results": [{"id": cmds[0]["id"], "ok": True},
                                                 {"id": cmds[2]["id"], "ok": False, "error": "not_delivered"}]})
    assert r.json()["acknowledged"] == 2
    notes = (await client.get("/notifications", headers=headers)).json()["items"]
    assert any(n["type"] == "bot.send_failed" for n in notes)


async def test_lead_stage_change_sends_a_note_in_the_customers_language(client, admin):
    _, headers = admin
    payload = bot_payload(conv=401, idempotency_key="l401")
    payload["customer"]["language"] = "ru"
    lead_id = (await send(client, payload)).json()["lead_id"]
    lead = (await client.get(f"/leads/{lead_id}", headers=headers)).json()
    pipeline = (await client.get("/pipelines", headers=headers)).json()[0]
    stage = {s["name"]: s["id"] for s in pipeline["stages"]}
    await client.patch(f"/leads/{lead_id}", json={"stage_id": stage["Связались"]}, headers=headers)
    await client.patch(f"/leads/{lead_id}", json={"stage_id": stage["Демо / встреча"]}, headers=headers)
    cmds = await pull(client)
    assert [c["payload"]["status"] for c in cmds] == ["claim", "claim"]
    assert cmds[0]["payload"]["notify"] is True and "text" not in cmds[0]["payload"]
    assert cmds[1]["payload"]["notify"] is False and cmds[1]["payload"]["text"].startswith("📅 Демо-встреча")
    assert lead["external_source"] == "cora_bot"

    r = await client.post(f"/integrations/bot/leads/{lead_id}/send", json={"text": "Salom"}, headers=headers)
    assert r.status_code == 202 and (await pull(client))[0]["payload"]["text"] == "Salom"


async def test_bot_changes_do_not_echo_back_and_customer_can_be_left_alone(client, admin):
    _, headers = admin
    tid = (await send(client, support_payload(conv=402))).json()["ticket_id"]
    await send(client, support_payload(conv=402, event="lead.claimed", key="c402"))  # done in the bot itself
    assert await pull(client) == []
    r = await client.put("/settings/bot_notify_customer", json={"value": False}, headers=headers)
    assert r.status_code == 200, r.text
    await client.patch(f"/support/{tid}", json={"status": "resolved"}, headers=headers)
    cmds = await pull(client)
    assert cmds[0]["payload"]["status"] == "done"  # no rating request, no message


async def test_pull_needs_a_fresh_signature(client):
    assert (await signed(client, "pull", {}, secret="wrong")).status_code == 401
    assert (await signed(client, "pull", {"ts": time.time() - 3600})).status_code == 401


async def test_rating_reaches_the_ticket_and_the_owner(client, admin):
    _, headers = admin
    tid = (await send(client, support_payload(conv=403))).json()["ticket_id"]
    await send(client, support_payload(conv=403, event="lead.rated", key="r403",
                                       service={"rating": 2, "reason": "Kech javob berishdi", "staff_name": "Ali"}))
    t = (await client.get(f"/support/{tid}", headers=headers)).json()
    assert t["extra"]["bot"]["rating"] == 2 and t["extra"]["bot"]["rating_reason"] == "Kech javob berishdi"
    notes = (await client.get("/notifications", headers=headers)).json()["items"]
    rated = [n for n in notes if n["type"] == "support.rated"]
    assert rated and rated[0]["title"].endswith("⭐⭐") and rated[0]["entity_type"] == "support"
    
