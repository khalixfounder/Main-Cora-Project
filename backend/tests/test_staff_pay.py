"""Staff tell the bot about a payment (receipt + one line) and it is booked; payments carry receipts and pay links."""
import base64
import hashlib
import hmac
import json
import time

from sqlalchemy import update

from app.core.db import SessionLocal
from app.models import User
from app.modules.integrations.staff_pay import parse
from tests.test_bot_integration import SECRET

PNG = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg==")


async def bot(client, data):
    body = json.dumps({**data, "ts": time.time()}).encode()
    sig = "sha256=" + hmac.new(SECRET.encode(), body, hashlib.sha256).hexdigest()
    r = await client.post("/integrations/bot/staff/payment", content=body,
                          headers={"Content-Type": "application/json", "X-Cora-Signature": sig})
    assert r.status_code == 200, r.text
    return r.json()


def photo():
    return {"data": base64.b64encode(PNG).decode(), "mime": "image/png", "name": "chek.png"}


async def link_tg(user_id: int, tg_id: int, lang: str = "uz"):
    async with SessionLocal() as s:
        await s.execute(update(User).where(User.id == user_id).values(tg_id=tg_id, language=lang))
        await s.commit()


async def setup(client, h):
    t3 = (await client.post("/tariffs", json={"name": "3 oy", "months": 3, "price": "900", "currency": "TJS"}, headers=h)).json()
    await client.post("/tariffs", json={"name": "1 oy", "months": 1, "price": "350", "currency": "TJS"}, headers=h)
    c = (await client.post("/customers", json={"business_name": "Tanga Market", "phone": "+992901112233",
                                               "currency": "TJS"}, headers=h)).json()
    other = (await client.post("/customers", json={"business_name": "Sanoat Savdo", "phone": "+992905556677"}, headers=h)).json()
    acc = (await client.post("/accounts", json={"name": "Humo", "currency": "UZS"}, headers=h)).json()
    return t3, c, other, acc


def test_parse_lines():
    p = parse("Tanga Market 3 oy to'lov qildi")
    assert p["months"] == 3 and p["kind"] == "subscription" and p["query"] == "tanga market"
    p = parse("Tanga market ustanovka uchun 1 200 000 so'm")
    assert p["kind"] == "installation" and p["amount"] == 1200000 and p["currency"] == "UZS"
    p = parse("#12 6 мес 1800 сомони")
    assert p["customer_id"] == 12 and p["months"] == 6 and p["amount"] == 1800 and p["currency"] == "TJS"
    assert parse("+992 90 111 22 33 1 oy")["phone"] == "992901112233"


async def test_receipt_and_line_book_a_confirmed_payment_on_the_primary_card(client, admin):
    user, h = admin
    _, c, _, acc = await setup(client, h)
    await link_tg(user.id, 7001)
    # not staff: the bot carries on as usual
    assert (await bot(client, {"tg_id": 99999, "text": "salom"})) == {"staff": False}
    # staff chatting about something else is not a payment
    assert (await bot(client, {"tg_id": 7001, "text": "salom"}))["handled"] is False

    r = await bot(client, {"tg_id": 7001, "text": "Tanga market 3 oy to'lov qildi"})
    assert "chek" in r["text"].lower() and "900 somoni" in r["text"]  # amount from the tariff, receipt asked
    r = await bot(client, {"tg_id": 7001, "file": photo()})
    assert "To'lov qo'shildi" in r["text"] and "parol" in r["text"] and not r["buttons"]
    pays = (await client.get(f"/customers/{c['id']}/payments", headers=h)).json()
    p = pays[0]
    assert p["status"] == "confirmed" and p["months"] == 3 and p["amount"] in ("900.00", "900")
    assert p["receipt"] and p["account_id"] == acc["id"]
    cust = (await client.get(f"/customers/{c['id']}", headers=h)).json()
    assert cust["next_payment_at"]

    # the bot never undoes money (old buttons included): only Cora, with the password
    r = await bot(client, {"tg_id": 7001, "button": f"x:{p['id']}"})
    assert "parol" in r["text"]
    assert (await client.get(f"/customers/{c['id']}/payments", headers=h)).json()[0]["status"] == "confirmed"


async def test_photo_first_then_pick_customer_and_period_by_buttons(client, admin):
    user, h = admin
    _, c, _, _ = await setup(client, h)
    await link_tg(user.id, 7002, "ru")
    r = await bot(client, {"tg_id": 7002, "file": photo()})
    assert "клиент" in r["text"]
    r = await bot(client, {"tg_id": 7002, "text": "tanga"})
    assert "За что" in r["text"]  # one clear match, now: installation or months
    datas = [b["data"] for row in r["buttons"] for b in row]
    assert "k:inst" in datas and "m:3" in datas
    r = await bot(client, {"tg_id": 7002, "button": "k:inst"})
    assert "сумму" in r["text"]  # no installation fee known yet
    r = await bot(client, {"tg_id": 7002, "text": "500"})
    assert "Платёж добавлен" in r["text"]
    pays = (await client.get(f"/customers/{c['id']}/payments", headers=h)).json()
    assert pays[0]["kind"] == "installation" and pays[0]["receipt"]


async def test_ambiguous_customer_gets_buttons_and_sales_needs_rights(client, admin, sales):
    user, h = admin
    await setup(client, h)
    await client.post("/customers", json={"business_name": "Tanga Market 2", "phone": "+992900000001"}, headers=h)
    await link_tg(user.id, 7003)
    r = await bot(client, {"tg_id": 7003, "text": "Tanga 1 oy", "file": photo()})
    picks = [b for row in r["buttons"] for b in row if b["data"].startswith("c:")]
    assert len(picks) >= 2
    r = await bot(client, {"tg_id": 7003, "button": picks[0]["data"]})
    assert "To'lov qo'shildi" in r["text"]
    r = await bot(client, {"tg_id": 7003, "text": "Kimdir 1 oy", "file": photo()})
    assert "d:drop" in json.dumps(r["buttons"])
    assert "Bekor" in (await bot(client, {"tg_id": 7003, "button": "d:drop"}))["text"]


async def test_receipt_upload_and_pay_links(client, admin):
    _, h = admin
    _, c, _, _ = await setup(client, h)
    p = (await client.post(f"/customers/{c['id']}/payments", json={"amount": "350000", "currency": "UZS", "kind": "installation"},
                           headers=h)).json()
    r = await client.put(f"/payments/{p['id']}/receipt", files={"file": ("chek.png", PNG, "image/png")}, headers=h)
    assert r.status_code == 200 and r.json()["receipt"]
    bad = await client.put(f"/payments/{p['id']}/receipt", files={"file": ("x.txt", b"hello", "text/plain")}, headers=h)
    assert bad.json()["error"]["code"] == "bad_receipt"

    links = (await client.get(f"/payments/{p['id']}/pay-links", headers=h)).json()
    assert links["links"] == [] and links["card"]["name"] == "Humo"
    r = await client.put("/paylinks/gateways/payme", json={"enabled": True, "config": {"merchant_id": "abc123"}}, headers=h)
    assert r.status_code == 200, r.text
    r = await client.put("/paylinks/gateways/click", json={"enabled": True, "config": {"service_id": "11", "merchant_id": "22"}},
                         headers=h)
    assert r.status_code == 200, r.text
    bad = await client.put("/paylinks/gateways/uzum", json={"enabled": True}, headers=h)
    assert bad.json()["error"]["code"] == "missing_keys"
    links = (await client.get(f"/payments/{p['id']}/pay-links", headers=h)).json()["links"]
    payme = next(x for x in links if x["provider"] == "payme")["url"]
    code = payme.rsplit("/", 1)[1]
    assert base64.b64decode(code).decode() == f"m=abc123;ac.order_id={p['id']};a=35000000;l=uz"
    click = next(x for x in links if x["provider"] == "click")["url"]
    assert "service_id=11" in click and "amount=350000.00" in click and f"transaction_param={p['id']}" in click
    # only so'm payments get gateway links
    p2 = (await client.post(f"/customers/{c['id']}/payments", json={"amount": "10", "currency": "TJS", "kind": "installation"},
                            headers=h)).json()
    l2 = (await client.get(f"/payments/{p2['id']}/pay-links", headers=h)).json()
    assert l2["links"] == [] and l2["uzs_only"] is True
    gw = (await client.get("/paylinks/gateways", headers=h)).json()
    assert {g["provider"] for g in gw} == {"payme", "click", "uzum"}


async def test_bot_takes_the_plan_price_from_settings_only(client, admin):
    user, h = admin
    _, c, _, _ = await setup(client, h)
    await link_tg(user.id, 7005)
    # a typed amount does not change the 3-month price set in Settings (900)
    r = await bot(client, {"tg_id": 7005, "text": "Tanga market 3 oy 100 somoni"})
    assert "900 somoni" in r["text"]
    await bot(client, {"tg_id": 7005, "button": "d:drop"})
    # a plan without a price is refused, nothing is booked
    r = await bot(client, {"tg_id": 7005, "text": "Tanga market 6 oy", "file": photo()})
    assert "narx qo'yilmagan" in r["text"]
    assert (await client.get(f"/customers/{c['id']}/payments", headers=h)).json() == []
