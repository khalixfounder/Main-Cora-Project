from tests.conftest import PASSWORD
async def _customer(client, h) -> int:
    r = await client.post("/customers", json={"business_name": "Kassa test", "phone": "+992900001122"}, headers=h)
    assert r.status_code == 201, r.text
    return r.json()["id"]


async def test_everything_lands_on_the_primary_card_with_balances_per_currency(client, admin, sales):
    _, h = admin
    _, hs = sales
    card = (await client.post("/accounts", json={"name": "Humo", "kind": "card", "card_number": "9860 1111 2222 3333",
                                                "holder": "Test Holder", "currency": "UZS"}, headers=h)).json()
    assert card["is_primary"] and card["card_number"] == "9860111122223333"  # the first account becomes primary
    cash = (await client.post("/accounts", json={"name": "Kassa", "kind": "cash", "currency": "TJS",
                                                "opening_balance": "1000"}, headers=h)).json()
    assert not cash["is_primary"]

    cid = await _customer(client, h)
    pay = (await client.post(f"/customers/{cid}/payments", json={"amount": "500", "currency": "TJS", "confirm": True,
                                                                  "kind": "installation"}, headers=h)).json()
    assert pay["account_id"] == card["id"]
    cats = (await client.get("/expenses/categories", headers=h)).json()
    rent = next(c for c in cats if c["name"] == "Ijara")
    ex = (await client.post("/expenses", json={"spent_on": "2026-12-05", "category_id": rent["id"], "amount": "120",
                                               "currency": "TJS"}, headers=h)).json()
    assert ex["account_id"] == card["id"]
    ex2 = (await client.post("/expenses", json={"spent_on": "2026-12-05", "category_id": rent["id"], "amount": "100",
                                                "currency": "TJS", "account_id": cash["id"]}, headers=h)).json()
    assert ex2["account_id"] == cash["id"]
    # a salary paid from HR is booked too
    emp = (await client.post("/hr/employees", json={"full_name": "Kassir", "salary": "300", "currency": "TJS"}, headers=h)).json()
    r = await client.post(f"/hr/employees/{emp['id']}/entries", json={"kind": "advance", "period": "2026-12", "amount": "80",
                                                                      "account_id": cash["id"]}, headers=h)
    assert r.status_code == 201, r.text
    # cash → card
    r = await client.post("/accounts/transfers", json={"from_account_id": cash["id"], "to_account_id": card["id"],
                                                       "amount": "200", "currency": "TJS"}, headers=h)
    assert r.status_code == 201, r.text

    lst = (await client.get("/accounts", headers=h)).json()
    by = {a["id"]: a for a in lst["items"]}
    assert by[card["id"]]["balance"] == {"UZS": "0.00", "TJS": "580.00"}  # 500 − 120 + 200
    assert by[cash["id"]]["balance"] == {"TJS": "620.00"}  # 1000 − 100 − 80 − 200
    assert lst["total"]["TJS"] == "1200.00"

    led = (await client.get(f"/accounts/{card['id']}/ledger", headers=h)).json()
    assert {x["type"] for x in led["items"]} == {"payment", "expense", "transfer"}
    assert led["items"][0]["balance_after"] == "580.00"

    # anyone signed in can read the card to send it to a customer; only finance sees balances
    req = (await client.get("/accounts/requisites", headers=hs)).json()
    assert req["account"]["card_number"] == "9860111122223333"
    assert (await client.get("/accounts", headers=hs)).status_code == 403

    # switching the primary moves where new money lands
    assert (await client.post(f"/accounts/{cash['id']}/primary", headers=h)).status_code == 200
    pay2 = (await client.post(f"/customers/{cid}/payments", json={"amount": "10", "currency": "TJS", "kind": "installation"},
                              headers=h)).json()
    assert pay2["account_id"] == cash["id"]
    # same account twice is refused; an account with history is closed, not erased
    bad = await client.post("/accounts/transfers", json={"from_account_id": cash["id"], "to_account_id": cash["id"],
                                                         "amount": "1", "currency": "TJS"}, headers=h)
    assert bad.json()["error"]["code"] == "transfer_same"
    assert (await client.delete(f"/accounts/{card['id']}", headers={**h, "X-Confirm-Password": PASSWORD})).status_code == 204
    closed = (await client.get("/accounts?include_closed=true", headers=h)).json()
    assert any(a["id"] == card["id"] and not a["is_active"] for a in closed["items"])


async def test_attach_unassigned_books_old_payments(client, admin):
    _, h = admin
    cid = await _customer(client, h)
    p = (await client.post(f"/customers/{cid}/payments", json={"amount": "70", "currency": "USD", "confirm": True,
                                                                "kind": "installation"}, headers=h)).json()
    assert p["account_id"] is None  # no account exists yet
    acc = (await client.post("/accounts", json={"name": "Visa", "currency": "USD"}, headers=h)).json()
    assert (await client.get("/accounts", headers=h)).json()["unassigned"]["payments"] == 1
    r = (await client.post(f"/accounts/{acc['id']}/attach-unassigned", headers=h)).json()
    assert r["payments"] == 1
    bal = (await client.get("/accounts", headers=h)).json()["items"][0]["balance"]
    assert bal["USD"] == "70.00"
