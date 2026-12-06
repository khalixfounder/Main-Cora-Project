"""Chats (every bot conversation in one place) and the analytics dashboard."""
from tests.conftest import create_user, login
from tests.test_bot_commands import pull
from tests.test_bot_integration import bot_payload, send
from tests.test_bot_support import set_tg, support_payload


def line(conv, text, ts, role="user", key=None, **extra):
    return {"event": "lead.message", "conversation_id": conv, "idempotency_key": key or f"m-{conv}-{ts}",
            "message": {"role": role, "text": text, "ts": ts, **extra}}


async def test_every_chat_in_one_place_admins_see_their_own(client, admin):
    _, boss = admin
    ali = await create_user("Ali", "ali@cora.uz", roles=["admin"])
    await create_user("Vali", "vali@cora.uz", roles=["admin"])
    await set_tg(ali.id, 111)
    ali_h, vali_h = await login(client, "ali@cora.uz"), await login(client, "vali@cora.uz")

    await send(client, support_payload(conv=600))  # transcript: 2 lines
    await send(client, support_payload(conv=600, event="lead.claimed", key="c600", manager={"id": 111, "name": "Ali"}))
    await send(client, line(600, "[manager] Printer kabelini tekshiring", 1700000300.0, role="assistant", author="Ali Valiyev"))
    lead_id = (await send(client, bot_payload(conv=601, idempotency_key="l601"))).json()["lead_id"]
    await send(client, line(601, "Narxi qancha?", 1700000400.0))

    chats = (await client.get("/chats", headers=boss)).json()
    assert chats["total"] == 2
    first, second = chats["items"]
    assert first["conversation_id"] == "601" and first["lead"]["id"] == lead_id and first["last_text"] == "Narxi qancha?"
    assert second["ticket"]["status"] == "in_progress" and "Ali Valiyev" in second["staff"] and second["count"] == 3

    # Ali sees only the ticket he took; Vali sees nothing
    assert [c["conversation_id"] for c in (await client.get("/chats", headers=ali_h)).json()["items"]] == ["600"]
    assert (await client.get("/chats", headers=vali_h)).json()["total"] == 0
    assert (await client.get("/chats/601/messages", headers=ali_h)).status_code == 404

    # search runs through the messages, filters by kind
    assert [c["conversation_id"] for c in (await client.get("/chats", params={"q": "kabel"}, headers=boss)).json()["items"]] == ["600"]
    assert (await client.get("/chats", params={"kind": "lead"}, headers=boss)).json()["total"] == 1

    msgs = (await client.get("/chats/600/messages", headers=ali_h)).json()
    assert msgs[-1]["author"] == "Ali Valiyev"
    chat = (await client.get("/chats/600", headers=ali_h)).json()
    assert chat["can_write"] is True and chat["name"]

    r = await client.post("/chats/600/send", json={"text": "Hal bo'ldimi?"}, headers=ali_h)
    assert r.status_code == 202
    assert (await pull(client))[-1]["payload"]["text"] == "Hal bo'ldimi?"
    cid = r.json()["command_id"]
    st = (await client.get("/integrations/commands/status", params={"ids": f"{cid},999999"}, headers=ali_h)).json()
    assert st["items"] == [{"id": cid, "status": "sent", "error": None}]
    _, admin_h = admin  # only the sender sees it
    assert (await client.get("/integrations/commands/status", params={"ids": str(cid)}, headers=admin_h)).json()["items"] == []
    assert (await client.post("/chats/601/send", json={"text": "x"}, headers=ali_h)).status_code == 404


async def test_analytics_dashboard(client, admin):
    _, h = admin
    c = (await client.post("/customers", json={"business_name": "Navruz"}, headers=h)).json()
    await client.post(f"/customers/{c['id']}/payments", json={"amount": "700", "confirm": True}, headers=h)
    await send(client, support_payload(conv=610))
    tid = (await client.get("/support", headers=h)).json()["items"][0]["id"]
    await client.patch(f"/support/{tid}", json={"status": "resolved"}, headers=h)
    lead_id = (await send(client, bot_payload(conv=611, idempotency_key="l611"))).json()["lead_id"]
    pipeline = (await client.get("/pipelines", headers=h)).json()[0]
    won = next(s for s in pipeline["stages"] if s["kind"] == "won")
    await client.patch(f"/leads/{lead_id}", json={"stage_id": won["id"]}, headers=h)
    await send(client, line(611, "Rahmat!", __import__("time").time()))

    for period in ("7d", "30d", "90d", "12m"):
        r = await client.get("/reports/analytics", params={"period": period}, headers=h)
        assert r.status_code == 200, r.text
    a = r.json()
    assert len(a["labels"]) == 12 and a["unit"] == "month"
    a = (await client.get("/reports/analytics", params={"period": "7d"}, headers=h)).json()
    k = a["kpis"]
    assert k["revenue"] == {"TJS": "700.00"} and sum(a["series"]["revenue"]["TJS"]) == 700
    assert k["leads"]["created"] == 1 and k["leads"]["won"] == 1 and k["leads"]["conversion"] == 1
    assert k["tickets"]["opened"] == 1 and k["tickets"]["resolved"] == 1 and k["tickets"]["avg_hours"] is not None
    assert k["installations"] == 1 and k["bot"]["client"] >= 1
    assert sum(a["series"]["leads_won"]) == 1 and sum(a["series"]["tickets_opened"]) == 1
    assert [f["count"] for f in a["funnel"] if f["kind"] == "won"] == [1]
    assert a["team"] and a["team"][0]["won"] == 1
    assert (await client.get("/reports/analytics", params={"period": "5y"}, headers=h)).status_code == 422


async def test_chat_lists_every_problem_of_the_customer(client, admin):
    _, boss = admin
    await send(client, support_payload(conv=700))
    await send(client, support_payload(conv=701))  # the same customer writes again, from another chat
    chat = (await client.get("/chats/700", headers=boss)).json()
    probs = chat["problems"]
    assert len(probs) == 2 and {p["same_chat"] for p in probs} == {True, False}
    assert probs[0]["status"] == "open" and probs[0]["problem"]
