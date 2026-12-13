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


async def test_profit_share_on_top_of_salary(client, admin):
    """10% of the month's profit: payments − expenses (salary payouts left out) − fixed salaries."""
    from datetime import date

    _, h = admin
    period = date.today().strftime("%Y-%m")
    boss = (await client.post("/hr/employees", json={"full_name": "Foyda Rahbar", "salary": "1000", "currency": "TJS",
                                                     "profit_percent": "10"}, headers=h)).json()
    assert boss["profit_percent"] == "10.00"
    clerk = (await client.post("/hr/employees", json={"full_name": "Oddiy Xodim", "salary": "500", "currency": "TJS"},
                               headers=h)).json()
    cid = (await client.post("/customers", json={"business_name": "Foyda test", "phone": "+992900003344"}, headers=h)).json()["id"]
    r = await client.post(f"/customers/{cid}/payments", json={"amount": "10000", "currency": "TJS", "confirm": True,
                                                               "kind": "installation"}, headers=h)
    assert r.status_code == 201, r.text
    rent = next(c for c in (await client.get("/expenses/categories", headers=h)).json() if c["name"] == "Ijara")
    await client.post("/expenses", json={"spent_on": f"{period}-05", "category_id": rent["id"], "amount": "2000",
                                         "currency": "TJS"}, headers=h)
    rows = {r["employee_id"]: r for r in (await client.get(f"/hr/payroll?period={period}", headers=h)).json()["rows"]}
    # profit = 10000 − 2000 − (1000 + 500) = 6500 → 10% = 650
    assert rows[boss["id"]]["profit_base"] == "6500.00" and rows[boss["id"]]["profit_share"] == "650.00"
    assert rows[boss["id"]]["due"] == "1650.00"
    assert rows[clerk["id"]]["profit_share"] == "0.00" and rows[clerk["id"]]["due"] == "500.00"
    # paying the boss (a payroll expense) does not shrink the profit the share is counted from
    paid = await client.post("/hr/payroll/pay", json={"employee_id": boss["id"], "period": period}, headers=h)
    assert paid.status_code == 201 and paid.json()["amount"] == "1650.00"
    rows = {r["employee_id"]: r for r in (await client.get(f"/hr/payroll?period={period}", headers=h)).json()["rows"]}
    assert rows[boss["id"]]["profit_share"] == "650.00" and rows[boss["id"]]["due"] == "0.00"
    # the percent can be changed and stays within 0..100
    upd = await client.patch(f"/hr/employees/{boss['id']}", json={"profit_percent": "12.5"}, headers=h)
    assert upd.json()["profit_percent"] == "12.50"
    assert (await client.patch(f"/hr/employees/{boss['id']}", json={"profit_percent": "101"}, headers=h)).status_code == 422


async def test_month_entries_list_and_remove_a_wrong_one(client, admin):
    _, h = admin
    e = (await client.post("/hr/employees", json={"full_name": "Xato Yozuv", "salary": "2000", "currency": "USD"}, headers=h)).json()
    for kind in ("advance", "salary"):
        r = await client.post(f"/hr/employees/{e['id']}/entries",
                              json={"kind": kind, "period": "2026-11", "amount": "2000", "paid_on": "2026-11-20"}, headers=h)
        assert r.status_code == 201, r.text
    row = next(r for r in (await client.get("/hr/payroll?period=2026-11", headers=h)).json()["rows"] if r["employee_id"] == e["id"])
    assert row["due"] == "-2000.00"  # paid twice: overpaid
    lst = (await client.get("/hr/entries?period=2026-11&currency=USD", headers=h)).json()
    mine = [x for x in lst if x["employee_id"] == e["id"]]
    assert {x["kind"] for x in mine} == {"advance", "salary"} and mine[0]["full_name"] == "Xato Yozuv"
    assert all(x["currency"] == "TJS" for x in (await client.get("/hr/entries?period=2026-11&currency=TJS", headers=h)).json())
    wrong = next(x for x in mine if x["kind"] == "salary")
    assert (await client.delete(f"/hr/entries/{wrong['id']}", headers=h)).status_code == 204
    row = next(r for r in (await client.get("/hr/payroll?period=2026-11", headers=h)).json()["rows"] if r["employee_id"] == e["id"])
    assert row["due"] == "0.00"
