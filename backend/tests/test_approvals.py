"""Money (and plans, settings, customers) change only with the owner's yes: his password, or his approval."""
from sqlalchemy import select

from app.core.db import SessionLocal
from app.models import BotCommand, Expense, Payment
from tests.conftest import PASSWORD, create_user, login
from tests.test_staff_pay import PNG, bot, link_tg, photo


def bare(h: dict) -> dict:
    return {k: v for k, v in h.items() if k != "X-Confirm-Password"}


async def _customer(client, h, **extra):
    t = (await client.post("/tariffs", json={"name": "1 oy", "months": 1, "price": "360", "currency": "TJS",
                                             "prices": {"TJS": "360"}}, headers=h)).json()
    c = (await client.post("/customers", json={"business_name": "Tanga Market", "phone": "+992901112233",
                                               "currency": "TJS", **extra}, headers=h)).json()
    return t, c


async def test_the_owner_types_his_password_for_every_money_change(client, admin):
    _, h = admin
    t, c = await _customer(client, h)
    r = await client.post(f"/customers/{c['id']}/payments", json={"amount": "360", "tariff_id": t["id"], "confirm": True},
                          headers=bare(h))
    assert r.status_code == 428 and r.json()["error"]["code"] == "password_required"
    r = await client.post("/accounts", json={"name": "Kassa", "kind": "cash", "currency": "TJS"}, headers=bare(h))
    assert r.status_code == 428
    r = await client.post(f"/customers/{c['id']}/payments", json={"amount": "360", "tariff_id": t["id"], "confirm": True},
                          headers=h)
    assert r.status_code == 201 and r.json()["status"] == "confirmed"
    # a pay link moves no money yet: no password for it
    r = await client.post(f"/customers/{c['id']}/payments", json={"amount": "360", "tariff_id": t["id"], "provider": "payme"},
                          headers=bare(h))
    assert r.status_code == 201 and r.json()["status"] == "pending"


async def test_staff_payment_waits_for_the_owner_then_is_made_as_asked(client, admin):
    owner, h = admin
    await link_tg(owner.id, 7001)
    t, c = await _customer(client, h)
    cashier = await create_user("Kassir", "kassir@cora.uz", grants={"payments.create": "all", "payments.view": "all",
                                                                    "customers.view": "all"})
    hc = await login(client, "kassir@cora.uz")
    body = {"amount": "360", "tariff_id": t["id"], "currency": "TJS"}
    r = await client.post(f"/customers/{c['id']}/payments", json=body, headers=hc)
    assert r.status_code == 409 and r.json()["error"]["code"] == "approval_pending"
    ar_id = r.json()["error"]["details"]["id"]
    # asking again is the same request, not a second one
    again = await client.post(f"/customers/{c['id']}/payments", json=body, headers=hc)
    assert again.json()["error"]["details"]["id"] == ar_id
    assert (await client.get(f"/customers/{c['id']}/payments", headers=h)).json() == []
    # the receipt can go along while it waits
    r = await client.put(f"/approvals/{ar_id}/receipt", files={"file": ("chek.png", PNG, "image/png")}, headers=hc)
    assert r.status_code == 200 and r.json()["has_receipt"]

    # the owner sees it in Cora and in his Telegram, with the two buttons
    mine = (await client.get("/approvals", headers=h)).json()
    assert mine[0]["id"] == ar_id and mine[0]["requester_name"] == "Kassir" and mine[0]["summary"]["what"] == "Tanga Market"
    assert (await client.get("/approvals/count", headers=h)).json()["pending"] == 1
    async with SessionLocal() as s:
        cmd = (await s.scalars(select(BotCommand).where(BotCommand.action == "staff_dm"))).all()[-1]
    assert cmd.payload["tg_id"] == 7001 and "Tanga Market" in cmd.payload["text"]
    assert [b["data"] for b in cmd.payload["buttons"][0]] == [f"ap:ok:{ar_id}", f"ap:no:{ar_id}"]
    # staff see only their own; nobody but the owner decides
    assert (await client.post(f"/approvals/{ar_id}/approve", headers=hc)).status_code == 403
    # approving needs his password
    assert (await client.post(f"/approvals/{ar_id}/approve", headers=bare(h))).status_code == 428
    r = await client.post(f"/approvals/{ar_id}/approve", headers=h)
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "done" and r.json()["result_id"]
    pays = (await client.get(f"/customers/{c['id']}/payments", headers=h)).json()
    assert len(pays) == 1 and pays[0]["status"] == "confirmed" and pays[0]["amount"] == "360.00"
    async with SessionLocal() as s:
        p = await s.get(Payment, pays[0]["id"])
        assert p.created_by_id == cashier.id and p.receipt_key  # still the cashier's entry, with the receipt
    # decided once only
    assert (await client.post(f"/approvals/{ar_id}/approve", headers=h)).json()["error"]["code"] == "approval_decided"
    note = (await client.get("/notifications", headers=hc)).json()
    items = note["items"] if isinstance(note, dict) else note
    assert any(n["type"] == "approval.done" for n in items)


async def test_rejected_and_cancelled_requests_change_nothing(client, admin):
    _, h = admin
    _, c = await _customer(client, h)
    await create_user("Hisobchi", "acc@cora.uz", grants={"expenses.manage": "all", "expenses.view": "all"})
    ha = await login(client, "acc@cora.uz")
    cats = (await client.get("/expenses/categories", headers=ha)).json()
    cat = next(x for x in cats if x.get("code") != "payroll")
    r = await client.post("/expenses", json={"category_id": cat["id"], "amount": "50", "currency": "TJS",
                                             "spent_on": "2026-12-09", "payee": "Ofis ijarasi"}, headers=ha)
    assert r.status_code == 409
    one = r.json()["error"]["details"]["id"]
    assert (await client.post(f"/approvals/{one}/reject", headers=h)).json()["status"] == "rejected"
    r = await client.post("/expenses", json={"category_id": cat["id"], "amount": "70", "currency": "TJS",
                                             "spent_on": "2026-12-09", "payee": "Taksi"}, headers=ha)
    two = r.json()["error"]["details"]["id"]
    assert (await client.post(f"/approvals/{two}/cancel", headers=ha)).json()["status"] == "cancelled"
    assert (await client.post(f"/approvals/{two}/approve", headers=h)).status_code == 422
    async with SessionLocal() as s:
        assert (await s.scalars(select(Expense).where(Expense.deleted_at.is_(None)))).all() == []
    # an approved expense is the accountant's own entry
    r = await client.post("/expenses", json={"category_id": cat["id"], "amount": "90", "currency": "TJS",
                                             "spent_on": "2026-12-09", "payee": "Internet"}, headers=ha)
    three = r.json()["error"]["details"]["id"]
    assert (await client.post(f"/approvals/{three}/approve", headers=h)).json()["status"] == "done"
    assert [e["payee"] for e in (await client.get("/expenses", headers=h)).json()["items"]] == ["Internet"]


async def test_owner_answers_from_his_telegram_and_bot_payments_wait_for_him(client, admin):
    owner, h = admin
    await link_tg(owner.id, 7101)
    _, c = await _customer(client, h)
    staff = await create_user("Menejer", "men@cora.uz", grants={"payments.create": "all", "payments.view": "all",
                                                                "customers.view": "all"})
    await link_tg(staff.id, 7102)
    out = await bot(client, {"tg_id": 7102, "text": "Tanga Market 1 oy", "file": photo()})
    assert out["handled"] and "#" in out["text"]
    assert (await client.get(f"/customers/{c['id']}/payments", headers=h)).json() == []
    ar = (await client.get("/approvals", headers=h)).json()[0]
    assert ar["action"] == "payment.create" and ar["has_receipt"] and ar["requester_name"] == "Menejer"
    # the staff member cannot approve his own from Telegram
    out = await bot(client, {"tg_id": 7102, "button": f"ap:ok:{ar['id']}"})
    assert "⛔" in out["text"]
    out = await bot(client, {"tg_id": 7101, "button": f"ap:ok:{ar['id']}"})
    assert "✅" in out["text"], out
    pays = (await client.get(f"/customers/{c['id']}/payments", headers=h)).json()
    assert len(pays) == 1 and pays[0]["status"] == "confirmed" and pays[0]["amount"] == "360.00" and pays[0]["receipt"]
    out = await bot(client, {"tg_id": 7101, "button": f"ap:ok:{ar['id']}"})
    assert "ℹ️" in out["text"]  # pressed twice: already done


async def test_customer_edits_follow_the_switch(client, admin, sales):
    _, h = admin
    seller, sh = sales
    c = (await client.post("/customers", json={"business_name": "Bozor"}, headers=sh)).json()
    r = await client.patch(f"/customers/{c['id']}", json={"phone": "+992900001122"}, headers=sh)
    assert r.status_code == 409
    assert (await client.put("/settings/approval_customers", json={"value": False}, headers=h)).status_code == 200
    r = await client.patch(f"/customers/{c['id']}", json={"phone": "+992900001122"}, headers=sh)
    assert r.status_code == 200, r.text
    # the switch is for customer data only: money still waits
    r = await client.post(f"/customers/{c['id']}/payments", json={"amount": "10", "confirm": True}, headers=sh)
    assert r.status_code == 409


async def test_a_request_that_cannot_be_done_is_marked_failed(client, admin):
    _, h = admin
    t, c = await _customer(client, h)
    await create_user("Kassir2", "k2@cora.uz", grants={"payments.create": "all", "customers.view": "all"})
    hk = await login(client, "k2@cora.uz")
    r = await client.post(f"/customers/{c['id']}/payments", json={"amount": "360", "tariff_id": t["id"]}, headers=hk)
    ar_id = r.json()["error"]["details"]["id"]
    # the plan loses its price before the owner answers
    await client.patch(f"/tariffs/{t['id']}", json={"price": "0", "prices": {}}, headers=h)
    r = await client.post(f"/approvals/{ar_id}/approve", headers=h)
    assert r.json()["status"] == "failed" and r.json()["error"] == "tariff_no_price"
    assert PASSWORD
