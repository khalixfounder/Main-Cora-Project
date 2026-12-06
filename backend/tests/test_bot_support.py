"""Everything from the Cora AI bot lands in the Hub: support tickets, chat history, alerts; admins see their own."""
from sqlalchemy import update

from app.core.db import SessionLocal
from app.modules.auth.models import User
from tests.conftest import create_user, login
from tests.test_bot_integration import bot_payload, send


def support_payload(conv=300, event="lead.handoff", key=None, **over):
    p = bot_payload(conv=conv, event=event, idempotency_key=key or f"s-{conv}-{event}",
                    kind="support", problem={"text": "Kassa printeri chiqarmayapti", "ts": 1.0},
                    transcript=[{"role": "user", "text": "Printer ishlamayapti", "ts": 1700000000.0},
                                {"role": "assistant", "text": "Operatorni ulayman", "ts": 1700000001.0}])
    p.update(over)
    return p


async def set_tg(user_id: int, tg_id: int) -> None:
    async with SessionLocal() as s:
        await s.execute(update(User).where(User.id == user_id).values(tg_id=tg_id))
        await s.commit()


async def test_problem_report_becomes_a_support_ticket_not_a_lead(client, admin):
    _, headers = admin
    customer = (await client.post("/customers", json={"business_name": "Rustam Market", "phone": "+992901112233"},
                                  headers=headers)).json()
    r = await send(client, support_payload())
    assert r.status_code == 200, r.text
    tid = r.json()["ticket_id"]
    assert (await client.get("/leads", headers=headers)).json()["total"] == 0

    t = (await client.get(f"/support/{tid}", headers=headers)).json()
    assert t["status"] == "open" and t["problem"] == "Kassa printeri chiqarmayapti"
    assert t["customer_id"] == customer["id"] and t["customer_name"] == "Rustam Market"
    msgs = (await client.get(f"/support/{tid}/messages", headers=headers)).json()
    assert [m["text"] for m in msgs] == ["Printer ishlamayapti", "Operatorni ulayman"]

    # The same history again plus one live line: nothing doubles.
    await send(client, support_payload(event="lead.claimed", key="s-claim"))
    await send(client, {"event": "lead.message", "conversation_id": 300, "idempotency_key": "m1",
                        "message": {"role": "user", "text": "Rahmat, ishladi", "ts": 1700000100.0}})
    msgs = (await client.get(f"/support/{tid}/messages", headers=headers)).json()
    assert len(msgs) == 3 and msgs[-1]["text"] == "Rahmat, ishladi"
    assert (await client.get(f"/support/{tid}", headers=headers)).json()["status"] == "in_progress"

    await send(client, support_payload(event="lead.done", key="s-done"))
    assert (await client.get(f"/support/{tid}", headers=headers)).json()["status"] == "resolved"
    # The customer comes back: reopened.
    await send(client, support_payload(key="s-again"))
    assert (await client.get(f"/support/{tid}", headers=headers)).json()["status"] == "open"
    counts = (await client.get("/support/counts", headers=headers)).json()
    assert counts["open"] == 1 and counts["active"] == 1

    notes = (await client.get("/notifications", headers=headers)).json()["items"]
    assert {n["type"] for n in notes} >= {"support.new", "support.reopened"}


async def test_admin_sees_only_own_tickets_and_leads_superadmin_sees_all(client, admin):
    _, boss = admin
    ali = await create_user("Ali", "ali@cora.uz", roles=["admin"])
    vali = await create_user("Vali", "vali@cora.uz", roles=["admin"])
    await set_tg(ali.id, 111)
    await set_tg(vali.id, 222)
    ali_h, vali_h = await login(client, "ali@cora.uz"), await login(client, "vali@cora.uz")

    # Ali claims a ticket and a lead in the bot -> both become Ali's.
    await send(client, support_payload(conv=301))
    await send(client, support_payload(conv=301, event="lead.claimed", key="c301", manager={"id": 111, "name": "Ali"}))
    lead_id = (await send(client, bot_payload(conv=302, idempotency_key="l302"))).json()["lead_id"]
    await send(client, bot_payload(conv=302, event="lead.claimed", idempotency_key="c302", manager={"id": 111, "name": "Ali"}))

    assert (await client.get("/support", headers=ali_h)).json()["total"] == 1
    assert (await client.get("/support", headers=vali_h)).json()["total"] == 0
    assert (await client.get("/support", headers=boss)).json()["total"] == 1
    assert (await client.get(f"/leads/{lead_id}", headers=ali_h)).status_code == 200
    assert (await client.get(f"/leads/{lead_id}", headers=vali_h)).status_code == 404
    assert (await client.get(f"/integrations/bot/leads/{lead_id}/messages", headers=vali_h)).status_code == 404

    tid = (await client.get("/support", headers=ali_h)).json()["items"][0]["id"]
    assert (await client.patch(f"/support/{tid}", json={"status": "resolved"}, headers=vali_h)).status_code == 404
    r = await client.patch(f"/support/{tid}", json={"status": "resolved"}, headers=ali_h)
    assert r.status_code == 200 and r.json()["status"] == "resolved"


async def test_bot_alerts_reach_the_responsible_admin_and_every_superadmin(client, admin):
    boss, boss_h = admin
    ali = await create_user("Ali", "ali@cora.uz", roles=["admin"])
    await set_tg(ali.id, 111)
    ali_h = await login(client, "ali@cora.uz")
    await send(client, bot_payload(conv=303, idempotency_key="l303"))
    await send(client, bot_payload(conv=303, event="lead.claimed", idempotency_key="c303", manager={"id": 111}))
    await send(client, {"event": "bot.notice", "conversation_id": 303, "idempotency_key": "n1",
                        "notice": {"text": "⚠️ Mijoz operator so'radi · conv#303\nIltimos javob bering", "ts": 1.0}})
    await send(client, {"event": "bot.notice", "conversation_id": None, "idempotency_key": "n2",
                        "notice": {"text": "✅ Support guruhi ulandi", "ts": 1.0}})

    def notices(h):
        return client.get("/notifications", headers=h)

    mine = [n for n in (await notices(ali_h)).json()["items"] if n["type"] == "bot.notice"]
    owner = [n for n in (await notices(boss_h)).json()["items"] if n["type"] == "bot.notice"]
    assert [n["title"] for n in mine] == ["⚠️ Mijoz operator so'radi · conv#303"]
    assert mine[0]["body"] == "Iltimos javob bering" and mine[0]["entity_type"] == "lead"
    assert len(owner) == 2  # the superadmin gets every alert, including system ones
