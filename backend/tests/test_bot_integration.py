import hashlib
import hmac
import json

from tests.conftest import create_user

SECRET = "bot-test-secret"
URL = "/integrations/bot/webhook"


def bot_payload(conv=101, event="lead.reported", **over):
    data = {
        "event": event,
        "conversation_id": conv,
        "idempotency_key": f"cora-conv-{conv}-{event}",
        "customer": {"name": "Rustam", "phone": "+992901112233", "language": "tg", "channel": "telegram",
                     "business_name": "Rustam Market", "city": "Dushanbe"},
        "order": {"status": "new_lead", "tier": "A", "score": 86, "package": "POS",
                  "budget_range_usd": "500-1500", "recommended_modules_names": ["Warehouse", "POS"]},
        "audit": {"pains": ["stock"], "goal": "Stop losses"},
        "calendar": {"demo_text": "tomorrow 15:00"},
        "conversation_url": "https://bot.example/admin/conv/101",
    }
    data.update(over)
    return data


async def send(client, payload, secret=SECRET):
    body = json.dumps(payload).encode()
    sig = "sha256=" + hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()
    return await client.post(URL, content=body, headers={
        "Content-Type": "application/json", "X-Cora-Event": payload["event"], "X-Cora-Signature": sig,
    })


async def test_bot_lead_appears_once_and_updates(client, admin):
    _, headers = admin
    r = await send(client, bot_payload())
    assert r.status_code == 200, r.text
    assert r.json()["created"] is True
    lead_id = r.json()["lead_id"]

    # The bot retries: same idempotency key -> no second lead.
    again = await send(client, bot_payload())
    assert again.json()["duplicate"] is True

    # Later event for the same conversation updates the same lead and moves it to "won".
    won = await send(client, bot_payload(event="lead.won", idempotency_key="cora-conv-101-lead.won"))
    assert won.json()["lead_id"] == lead_id and won.json()["created"] is False

    lead = (await client.get(f"/leads/{lead_id}", headers=headers)).json()
    assert "title" in lead, lead
    assert lead["title"] == "Rustam Market"
    assert lead["phone"] == "+992901112233"
    assert lead["status"] == "won"
    assert lead["external_source"] == "cora_bot"
    assert lead["extra"]["bot"]["tier"] == "A"

    events = (await client.get(f"/leads/{lead_id}/events", headers=headers)).json()
    assert [e["payload"].get("event") for e in events if e["type"] == "bot"] == ["lead.won", "lead.reported"] or \
        sorted(e["payload"].get("event") for e in events if e["type"] == "bot") == ["lead.reported", "lead.won"]

    notes = (await client.get("/notifications", headers=headers)).json()["items"]
    assert any(n["type"] == "lead.new" and n["entity_id"] == lead_id for n in notes)


async def test_bot_links_existing_lead_by_phone(client, admin):
    _, headers = admin
    r = await client.post("/leads", json={"title": "Typed by hand", "phone": "+992901112233"}, headers=headers)
    manual_id = r.json()["id"]
    res = await send(client, bot_payload(conv=7, idempotency_key="k7"))
    assert res.json()["lead_id"] == manual_id
    lead = (await client.get(f"/leads/{manual_id}", headers=headers)).json()
    assert lead["title"] == "Typed by hand"  # nothing a person typed is overwritten


async def test_bot_webhook_rejects_bad_signature(client, admin):
    r = await send(client, bot_payload(), secret="wrong")
    assert r.status_code == 401
    r = await client.post(URL, json=bot_payload())
    assert r.status_code == 401


async def test_bot_responsible_setting(client, admin):
    _, headers = admin
    seller = await create_user("Seller", "seller@cora.uz", roles=["sales"])
    await client.put("/settings/bot_responsible_id", json={"value": seller.id}, headers=headers)
    r = await send(client, bot_payload(conv=9, idempotency_key="k9"))
    lead = (await client.get(f"/leads/{r.json()['lead_id']}", headers=headers)).json()
    assert lead["responsible_id"] == seller.id


async def test_bot_reminders_and_notes_land_on_the_lead(client, admin):
    _, headers = admin
    payload = bot_payload(
        conv=55, idempotency_key="k55",
        task={"title": "Call CORA lead #55", "due_in_minutes": 15, "priority": "high"},
        calendar={"demo_text": "ertaga 15:00", "demo_iso": "2030-01-10T15:00:00+05:00"},
        audit={"pains": ["stock"], "clarify_at_demo": ["Nechta kassa bor?"], "quotes": ["Ombor nazorati kerak"]},
    )
    lead_id = (await send(client, payload)).json()["lead_id"]
    # The bot sends the same notes again with the handoff: nothing is doubled.
    await send(client, {**payload, "event": "lead.handoff", "idempotency_key": "k55-h"})

    tasks = (await client.get("/tasks", params={"lead_id": lead_id, "status": "all"}, headers=headers)).json()["items"]
    titles = sorted(t["title"] for t in tasks)
    assert titles == ["Demo: Rustam Market", "Qo'ng'iroq qilish: Rustam Market"], titles
    demo = next(t for t in tasks if t["title"].startswith("Demo"))
    assert demo["due_at"].startswith("2030-01-10T10:00")

    events = (await client.get(f"/leads/{lead_id}/events", headers=headers)).json()
    notes = [e["payload"]["text"] for e in events if e["type"] == "note"]
    assert sorted(notes) == ["Nechta kassa bor?", "Ombor nazorati kerak"]

    # A manager claims the lead in the bot: the call reminder is closed, the demo stays.
    await send(client, bot_payload(conv=55, event="lead.claimed", idempotency_key="k55-c"))
    tasks = (await client.get("/tasks", params={"lead_id": lead_id, "status": "all"}, headers=headers)).json()["items"]
    status = {t["title"].split(":")[0]: t["status"] for t in tasks}
    assert status == {"Qo'ng'iroq qilish": "done", "Demo": "open"}, status
