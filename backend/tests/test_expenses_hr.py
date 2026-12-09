from tests.conftest import PASSWORD
async def test_expenses_in_three_currencies_by_category(client, admin, sales):
    _, h = admin
    _, hs = sales
    cats = (await client.get("/expenses/categories", headers=h)).json()
    rent = next(c for c in cats if c["name"] == "Ijara")
    payroll = next(c for c in cats if c["code"] == "payroll")
    for amount, cur in (("3000", "TJS"), ("1200000", "UZS"), ("150", "USD"), ("500", "TJS")):
        r = await client.post("/expenses", json={"spent_on": "2026-12-05", "category_id": rent["id"], "amount": amount,
                                                 "currency": cur, "payee": "Uy egasi"}, headers=h)
        assert r.status_code == 201, r.text
    lst = (await client.get("/expenses?date_from=2026-12-01&date_to=2026-12-31", headers=h)).json()
    assert lst["totals"] == {"TJS": "3500.00", "UZS": "1200000.00", "USD": "150.00"}
    assert lst["by_category"][0]["category_id"] == rent["id"]
    # salaries are only written from HR
    r = await client.post("/expenses", json={"spent_on": "2026-12-05", "category_id": payroll["id"], "amount": "1"}, headers=h)
    assert r.json()["error"]["code"] == "payroll_from_hr"
    # no right, no access
    assert (await client.get("/expenses", headers=hs)).status_code == 403
    one = lst["items"][0]["id"]
    assert (await client.patch(f"/expenses/{one}", json={"amount": "3100"}, headers=h)).json()["amount"] == "3100.00"
    assert (await client.delete(f"/expenses/{one}", headers={**h, "X-Confirm-Password": PASSWORD})).status_code == 204
    rep = (await client.get("/reports/subscriptions?month=2026-12", headers=h)).json()
    assert "expenses" in rep and "profit" in rep


async def test_payroll_month_advance_bonus_fine_and_pay(client, admin):
    _, h = admin
    e = (await client.post("/hr/employees", json={"full_name": "Ali Valiyev", "position": "Ustanovkachi",
                                                  "salary": "3000", "currency": "TJS", "hired_on": "2026-01-10"},
                           headers=h)).json()
    for kind, amount in (("advance", "1000"), ("bonus", "500"), ("deduction", "200")):
        r = await client.post(f"/hr/employees/{e['id']}/entries",
                              json={"kind": kind, "period": "2026-12", "amount": amount, "paid_on": "2026-12-15"}, headers=h)
        assert r.status_code == 201, r.text
    sheet = (await client.get("/hr/payroll?period=2026-12", headers=h)).json()
    row = next(r for r in sheet["rows"] if r["employee_id"] == e["id"])
    assert row["due"] == "2300.00"  # 3000 + 500 − 200 − 1000
    paid = await client.post("/hr/payroll/pay", json={"employee_id": e["id"], "period": "2026-12"}, headers=h)
    assert paid.status_code == 201 and paid.json()["amount"] == "2300.00"
    sheet = (await client.get("/hr/payroll?period=2026-12", headers=h)).json()
    assert next(r for r in sheet["rows"] if r["employee_id"] == e["id"])["due"] == "0.00"
    again = await client.post("/hr/payroll/pay", json={"employee_id": e["id"], "period": "2026-12"}, headers=h)
    assert again.json()["error"]["code"] == "hr_nothing_due"
    # the advance and the salary left the till: they are expenses (bonus and fine are not)
    ex = (await client.get("/expenses?date_from=2026-12-01&date_to=2026-12-31", headers=h)).json()
    assert ex["totals"]["TJS"] == "3300.00" and all(i["payroll"] for i in ex["items"])
    assert (await client.patch(f"/expenses/{ex['items'][0]['id']}", json={"amount": "1"}, headers=h)).status_code == 422
    # someone with history is not deleted, only marked as left
    assert (await client.delete(f"/hr/employees/{e['id']}", headers=h)).json()["error"]["code"] == "hr_has_history"
    card = (await client.get(f"/hr/employees/{e['id']}", headers=h)).json()
    assert len(card["entries"]) == 4
    # removing a mistaken advance removes its expense too
    adv = next(x for x in card["entries"] if x["kind"] == "advance")
    assert (await client.delete(f"/hr/entries/{adv['id']}", headers={**h, "X-Confirm-Password": PASSWORD})).status_code == 204
    ex = (await client.get("/expenses?date_from=2026-12-01&date_to=2026-12-31", headers=h)).json()
    assert ex["totals"]["TJS"] == "2300.00"


async def test_absences_and_import_from_team(client, admin, sales):
    _, h = admin
    r = await client.post("/hr/employees/import-users", headers=h)
    assert r.json()["added"] == 2
    assert (await client.post("/hr/employees/import-users", headers=h)).json()["added"] == 0
    emp = (await client.get("/hr/employees", headers=h)).json()["items"][0]
    bad = await client.post(f"/hr/employees/{emp['id']}/absences",
                            json={"kind": "vacation", "starts_on": "2026-12-10", "ends_on": "2026-12-01"}, headers=h)
    assert bad.json()["error"]["code"] == "hr_bad_dates"
    ok = await client.post(f"/hr/employees/{emp['id']}/absences",
                           json={"kind": "sick", "starts_on": "2026-12-01", "ends_on": "2026-12-03"}, headers=h)
    assert ok.status_code == 201 and ok.json()["days"] == 3
    sheet = (await client.get("/hr/payroll?period=2026-12", headers=h)).json()
    assert next(r for r in sheet["rows"] if r["employee_id"] == emp["id"])["days_away"] == 3


async def test_expense_trend_by_month_and_currency(client, admin):
    from datetime import date

    _, h = admin
    cats = (await client.get("/expenses/categories", headers=h)).json()
    rent = next(c for c in cats if c["name"] == "Ijara")
    today = date.today().isoformat()
    for amount, cur in (("100", "TJS"), ("50", "TJS"), ("20", "USD")):
        await client.post("/expenses", json={"spent_on": today, "category_id": rent["id"], "amount": amount, "currency": cur}, headers=h)
    tr = (await client.get("/expenses/trend?months=6", headers=h)).json()
    assert len(tr["months"]) == 6 and tr["months"][-1] == today[:7]
    assert tr["series"]["TJS"][-1] == "150.00" and tr["series"]["USD"][-1] == "20.00"
    assert tr["series"]["TJS"][0] == "0.00"
