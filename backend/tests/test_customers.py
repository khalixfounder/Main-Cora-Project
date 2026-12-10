import base64

from tests.conftest import PASSWORD
from datetime import datetime, timedelta, timezone

from sqlalchemy import select, update

from app.core.db import SessionLocal
from app.modules.customers.models import Customer
from app.modules.customers.service import run_billing_jobs
from app.modules.notifications.models import Notification


def _dt(value: str) -> datetime:
    return datetime.fromisoformat(value)


async def _tariff(client, h, months=3, price="900000"):
    r = await client.post("/tariffs", json={"name": f"{months} oy", "product": "POS", "months": months, "price": price}, headers=h)
    assert r.status_code == 201, r.text
    return r.json()


async def test_new_customer_starts_trial_from_settings(client, admin):
    _, h = admin
    await client.put("/settings/trial_days", json={"value": 7}, headers=h)
    r = await client.post("/customers", json={"business_name": "Nur Market", "phone": "+998901000000"}, headers=h)
    assert r.status_code == 201, r.text
    c = r.json()
    assert c["subscription_status"] == "trial"
    days = (_dt(c["next_payment_at"]) - _dt(c["created_at"])).days
    assert days == 7
    subs = (await client.get(f"/customers/{c['id']}/subscriptions", headers=h)).json()
    assert subs[0]["is_trial"] is True


async def test_invalid_setting_rejected(client, admin):
    _, h = admin
    r = await client.put("/settings/trial_days", json={"value": "abc"}, headers=h)
    assert r.status_code == 422
    r = await client.put("/settings/amo_sync_mode", json={"value": "sometimes"}, headers=h)
    assert r.status_code == 422


async def test_payment_confirm_extends_from_due_date(client, admin):
    _, h = admin
    tariff = await _tariff(client, h, months=3)
    c = (await client.post("/customers", json={"business_name": "A", "tariff_id": tariff["id"]}, headers=h)).json()
    trial_end = _dt(c["next_payment_at"])

    p = (await client.post(f"/customers/{c['id']}/payments", json={"amount": "900000"}, headers=h)).json()
    assert p["status"] == "pending"
    r = await client.post(f"/payments/{p['id']}/confirm", headers=h)
    assert r.status_code == 200
    assert r.json()["months"] == 3

    c = (await client.get(f"/customers/{c['id']}", headers=h)).json()
    assert c["subscription_status"] == "active"
    assert c["status"] == "active"
    new_due = _dt(c["next_payment_at"])
    assert (new_due - trial_end).days in range(89, 93)

    # Confirming twice is refused.
    again = await client.post(f"/payments/{p['id']}/confirm", headers=h)
    assert again.status_code == 422, again.text


async def test_cancel_confirmed_payment_reverts_due_date(client, admin):
    _, h = admin
    tariff = await _tariff(client, h, months=1)
    c = (await client.post("/customers", json={"business_name": "B", "tariff_id": tariff["id"]}, headers=h)).json()
    trial_end = c["next_payment_at"]
    p = (await client.post(f"/customers/{c['id']}/payments", json={"amount": "300000", "confirm": True}, headers=h)).json()
    assert p["status"] == "confirmed"
    # cancelling money asks for the person's own password: none, wrong, then right
    bare = {k: v for k, v in h.items() if k != "X-Confirm-Password"}
    r = await client.post(f"/payments/{p['id']}/cancel", json={"reason": "Xato kiritildi"}, headers=bare)
    assert r.status_code == 428 and r.json()["error"]["code"] == "password_required"
    r = await client.post(f"/payments/{p['id']}/cancel", json={"reason": "Xato"},
                          headers={**bare, "X-Confirm-Password": "b64:" + base64.b64encode(b"wrong-one").decode()})
    assert r.status_code == 428 and r.json()["error"]["code"] == "bad_password"
    assert (await client.get(f"/customers/{c['id']}/payments", headers=h)).json()[0]["status"] == "confirmed"
    r = await client.post(f"/payments/{p['id']}/cancel", json={"reason": "Xato kiritildi"},
                          headers={**bare, "X-Confirm-Password": "b64:" + base64.b64encode(PASSWORD.encode()).decode()})
    assert r.status_code == 200
    c = (await client.get(f"/customers/{c['id']}", headers=h)).json()
    assert _dt(c["next_payment_at"]) == _dt(trial_end)


async def test_sales_cannot_confirm_payment(client, admin, sales):
    _, h = admin
    seller, sh = sales
    c = (await client.post("/customers", json={"business_name": "C"}, headers=sh)).json()
    assert c["attached_user_id"] == seller.id
    # a seller cannot put money in by himself: it becomes a request to the owner, nothing is booked yet
    r = await client.post(f"/customers/{c['id']}/payments", json={"amount": "100", "confirm": True}, headers=sh)
    assert r.status_code == 409 and r.json()["error"]["code"] == "approval_pending"
    assert (await client.get(f"/customers/{c['id']}/payments", headers=h)).json() == []
    # a pending payment the owner entered: the seller may not confirm it
    p = (await client.post(f"/customers/{c['id']}/payments", json={"amount": "100"}, headers=h)).json()
    assert (await client.post(f"/payments/{p['id']}/confirm", headers=sh)).status_code == 403
    assert (await client.post(f"/payments/{p['id']}/confirm", headers=h)).status_code == 200


async def test_overdue_job_marks_debtors_and_notifies_once(client, admin, sales):
    _, h = admin
    seller, sh = sales
    tariff = await _tariff(client, h, months=1, price="250000")
    c = (await client.post(
        "/customers", json={"business_name": "Qarzdor", "tariff_id": tariff["id"], "attached_user_id": seller.id,
                            "region": "Navoiy"}, headers=h,
    )).json()
    soon = (await client.post("/customers", json={"business_name": "Yaqin"}, headers=h)).json()

    past = datetime.now(timezone.utc) - timedelta(days=5)
    async with SessionLocal() as s:
        await s.execute(update(Customer).where(Customer.id == c["id"]).values(next_payment_at=past))
        await s.execute(update(Customer).where(Customer.id == soon["id"])
                        .values(next_payment_at=datetime.now(timezone.utc) + timedelta(days=2)))
        await s.commit()

    async with SessionLocal() as s:
        result = await run_billing_jobs(s)
        await s.commit()
    assert result == {"overdue_marked": 1, "reminders": 1}
    async with SessionLocal() as s:  # running again does not notify twice
        assert await run_billing_jobs(s) == {"overdue_marked": 0, "reminders": 1}
        await s.commit()

    async with SessionLocal() as s:
        notes = (await s.scalars(select(Notification).where(Notification.type == "payment.overdue"))).all()
        reminders = (await s.scalars(select(Notification).where(Notification.type == "payment.due_soon"))).all()
    assert {n.user_id for n in notes} == {seller.id, 1}  # attached seller + superadmin
    assert len(notes) == 2
    assert len(reminders) == 1

    debtors = (await client.get("/customers/debtors", headers=h)).json()
    assert [d["customer"]["id"] for d in debtors] == [c["id"]]
    assert debtors[0]["days_overdue"] == 5
    assert debtors[0]["expected_amount"] == "250000.00"
    assert debtors[0]["tariff_name"] == tariff["name"]
    assert debtors[0]["last_payment"] is None and debtors[0]["pending"] is None

    # Age groups, search, payments waiting for confirmation and what falls due soon.
    assert len((await client.get("/customers/debtors", params={"bucket": "1-7"}, headers=h)).json()) == 1
    assert (await client.get("/customers/debtors", params={"bucket": "8-30"}, headers=h)).json() == []
    assert (await client.get("/customers/debtors", params={"q": "zzz"}, headers=h)).json() == []
    assert [d["customer"]["id"] for d in (await client.get("/customers/debtors", params={"view": "soon"}, headers=h)).json()] == [soon["id"]]
    await client.post(f"/customers/{c['id']}/payments", json={"amount": "100000"}, headers=h)
    summary = (await client.get("/customers/debtors/summary", headers=h)).json()
    assert summary["count"] == 1 and summary["sums"] == {"TJS": "250000.00"}
    assert [b["count"] for b in summary["buckets"]] == [1, 0, 0, 0]
    assert summary["owners"][0]["user_id"] == seller.id
    assert summary["pending"]["count"] == 1 and summary["pending"]["sums"] == {"TJS": "100000.00"}
    assert summary["soon"]["count"] == 1
    assert (await client.get("/customers/debtors", headers=h)).json()[0]["pending"]["count"] == 1

    csv_resp = await client.get("/customers/debtors/export.csv", headers=h)
    assert csv_resp.status_code == 200
    assert "Qarzdor" in csv_resp.text

    # Paying clears the debt.
    await client.post(f"/customers/{c['id']}/payments", json={"amount": "250000", "confirm": True}, headers=h)
    assert (await client.get("/customers/debtors", headers=h)).json() == []


async def test_blocking_sets_blocked_at_and_churn_report(client, admin):
    _, h = admin
    c = (await client.post("/customers", json={"business_name": "D"}, headers=h)).json()
    r = await client.patch(f"/customers/{c['id']}", json={"status": "blocked"}, headers=h)
    assert r.json()["blocked_at"] is not None
    report = (await client.get("/reports/subscriptions", headers=h)).json()
    assert report["churned_customers"] == 1
    assert report["new_customers"] == 1


async def test_revenue_and_mrr_report(client, admin):
    _, h = admin
    tariff = await _tariff(client, h, months=6, price="1200000")
    c = (await client.post("/customers", json={"business_name": "E", "tariff_id": tariff["id"]}, headers=h)).json()
    await client.post(f"/customers/{c['id']}/payments", json={"amount": "1200000", "confirm": True}, headers=h)
    report = (await client.get("/reports/subscriptions", headers=h)).json()
    assert report["revenue"] == {"TJS": "1200000.00"}
    assert report["mrr"] == {"TJS": "200000.00"}
    assert report["payments_count"] == 1


async def test_customer_changes_are_audited(client, admin):
    _, h = admin
    c = (await client.post("/customers", json={"business_name": "F"}, headers=h)).json()
    await client.patch(f"/customers/{c['id']}", json={"phone": "+998935554433"}, headers=h)
    log = (await client.get("/audit", params={"entity_type": "customers", "entity_id": c["id"]}, headers=h)).json()
    actions = [x["action"] for x in log["items"]]
    assert actions == ["customer.update", "customer.create"]
    assert log["items"][0]["after"] == {"phone": "+998935554433"}


async def test_full_export(client, admin):
    _, h = admin
    await client.post("/leads", json={"title": "Eksport lid"}, headers=h)
    r = await client.get("/export/leads.csv", headers=h)
    assert r.status_code == 200
    assert "Eksport lid" in r.text


async def test_default_tariffs_seeded(client, admin):
    _, h = admin
    months = [t["months"] for t in (await client.get("/tariffs", headers=h)).json()]
    assert months == [1, 3, 6, 9, 12]


async def test_installation_trial_runs_from_install_day(client, admin):
    _, h = admin
    installed = (datetime.now(timezone.utc) - timedelta(days=20)).isoformat()
    c = (await client.post(
        "/customers",
        json={"business_name": "Eski ustanovka", "installed_at": installed, "devices_count": 2},
        headers=h,
    )).json()
    # 14-day trial from 20 days ago is already over.
    assert c["subscription_status"] == "overdue"
    assert (_dt(c["next_payment_at"]) - _dt(c["installed_at"])).days == 14
    assert c["installed_by_id"] == 1


async def test_nine_month_payment_after_trial(client, admin):
    _, h = admin
    nine = next(t for t in (await client.get("/tariffs", headers=h)).json() if t["months"] == 9)
    # prices are set once in Settings; the payment takes them from there
    r = await client.patch(f"/tariffs/{nine['id']}", json={"prices": {"UZS": "2700000"}, "price": "2700000", "currency": "UZS"},
                           headers=h)
    assert r.status_code == 200, r.text
    c = (await client.post("/customers", json={"business_name": "G", "currency": "UZS"}, headers=h)).json()
    r = await client.post(
        f"/customers/{c['id']}/payments",
        json={"amount": "2700000", "currency": "UZS", "tariff_id": nine["id"], "confirm": True}, headers=h,
    )
    assert r.status_code == 201, r.text
    c2 = (await client.get(f"/customers/{c['id']}", headers=h)).json()
    assert c2["tariff_id"] == nine["id"]
    assert (_dt(c2["next_payment_at"]) - _dt(c["next_payment_at"])).days in range(272, 277)


async def test_block_and_unblock(client, admin):
    _, h = admin
    c = (await client.post("/customers", json={"business_name": "H"}, headers=h)).json()
    r = (await client.post(f"/customers/{c['id']}/block", json={"reason": "To'lamadi"}, headers=h)).json()
    assert r["status"] == "blocked" and r["subscription_status"] == "blocked"
    r = (await client.post(f"/customers/{c['id']}/unblock", json={}, headers=h)).json()
    assert r["status"] == "active" and r["subscription_status"] == "trial"
    assert r["blocked_at"] is None


async def test_dashboard(client, admin):
    _, h = admin
    c = (await client.post("/customers", json={"business_name": "I"}, headers=h)).json()
    async with SessionLocal() as s:
        await s.execute(update(Customer).where(Customer.id == c["id"])
                        .values(next_payment_at=datetime.now(timezone.utc) + timedelta(days=1)))
        await s.commit()
    d = (await client.get("/reports/dashboard", headers=h)).json()
    assert d["total"] == 1
    assert d["installed_this_month"] == 1
    assert d["trial_ending"]["total"] == 1
    assert d["trial_ending"]["items"][0]["business_name"] == "I"
    assert "mrr" in d and "revenue_this_month" in d


async def test_tariff_prices_per_currency_and_usd_payment(client, admin):
    _, headers = admin
    t = (await client.post("/tariffs", json={
        "name": "Q", "months": 3, "price": "900", "currency": "TJS",
        "prices": {"TJS": "900", "UZS": "1000000", "USD": "85"},
    }, headers=headers)).json()
    assert t["prices"] == {"TJS": "900", "UZS": "1000000", "USD": "85"}
    c = (await client.post("/customers", json={"business_name": "Dollar Shop", "currency": "USD", "tariff_id": t["id"]},
                           headers=headers)).json()
    assert c["currency"] == "USD"
    r = await client.post(f"/customers/{c['id']}/payments", json={
        "tariff_id": t["id"], "amount": "85", "currency": "USD", "confirm": True,
    }, headers=headers)
    assert r.status_code in (200, 201), r.text
    assert r.json()["currency"] == "USD"
    dash = (await client.get("/reports/dashboard", headers=headers)).json()
    assert dash["mrr"] == {"USD": "28.33"}
    bad = await client.post(f"/customers/{c['id']}/payments", json={"amount": "1", "currency": "EUR"}, headers=headers)
    assert bad.status_code == 422


async def test_payments_summary_and_search(client, admin):
    _, h = admin
    a = (await client.post("/customers", json={"business_name": "Navruz Market"}, headers=h)).json()
    b = (await client.post("/customers", json={"business_name": "Bahor Dorixona"}, headers=h)).json()
    await client.post(f"/customers/{a['id']}/payments", json={"amount": "500", "confirm": True}, headers=h)
    await client.post(f"/customers/{b['id']}/payments", json={"amount": "200"}, headers=h)

    summary = (await client.get("/payments/summary", headers=h)).json()
    assert summary["counts"] == {"pending": 1, "confirmed": 1, "cancelled": 0}
    assert summary["sums"]["confirmed"] == {"TJS": "500.00"}
    assert summary["sums"]["pending"] == {"TJS": "200.00"}
    assert summary["month"]["sums"] == {"TJS": "500.00"} and summary["month"]["count"] == 1

    found = (await client.get("/payments", params={"q": "bahor"}, headers=h)).json()
    assert [p["customer_name"] for p in found["items"]] == ["Bahor Dorixona"]
    only = (await client.get("/payments/summary", params={"q": "navruz"}, headers=h)).json()
    assert only["counts"]["pending"] == 0 and only["counts"]["confirmed"] == 1


async def test_tariffs_can_be_deleted_without_losing_history(client, admin, sales):
    _, h = admin
    _, hs = sales
    unused = await _tariff(client, h, months=2)
    used = await _tariff(client, h, months=3)
    c = (await client.post("/customers", json={"business_name": "A", "tariff_id": used["id"]}, headers=h)).json()
    assert (await client.delete(f"/tariffs/{unused['id']}", headers=hs)).status_code == 403
    assert (await client.delete(f"/tariffs/{unused['id']}", headers=h)).status_code == 204
    assert (await client.delete(f"/tariffs/{used['id']}", headers=h)).status_code == 204
    left = [t["id"] for t in (await client.get("/tariffs", params={"include_inactive": True}, headers=h)).json()]
    assert unused["id"] not in left and used["id"] not in left
    # the customer still names it, but it can't be chosen again
    assert (await client.get(f"/customers/{c['id']}", headers=h)).json()["tariff_id"] == used["id"]
    r = await client.post("/customers", json={"business_name": "B", "tariff_id": used["id"]}, headers=h)
    assert r.status_code == 404
    assert (await client.delete(f"/tariffs/{used['id']}", headers=h)).status_code == 404


async def test_task_delete(client, admin, sales):
    _, h = admin
    _, hs = sales
    mine = (await client.post("/tasks", json={"title": "Xato vazifa"}, headers=hs)).json()
    other = (await client.post("/tasks", json={"title": "Admindan"}, headers=h)).json()
    assert (await client.delete(f"/tasks/{mine['id']}", headers=hs)).status_code == 204
    assert (await client.delete(f"/tasks/{other['id']}", headers=hs)).status_code == 404  # not even visible
    assert (await client.delete(f"/tasks/{other['id']}", headers=h)).status_code == 204


async def test_tariff_bonus_months_extend_the_period(client, admin):
    _, h = admin
    r = await client.post("/tariffs", json={"name": "6+2", "months": 6, "bonus_months": 2, "price": "1000"}, headers=h)
    assert r.status_code == 201, r.text
    tariff = r.json()
    assert tariff["bonus_months"] == 2
    c = (await client.post("/customers", json={"business_name": "Bonus Market", "phone": "+992900000777",
                                               "tariff_id": tariff["id"]}, headers=h)).json()
    paid_at = "2026-01-10T09:00:00+00:00"
    await client.patch(f"/customers/{c['id']}", json={"next_payment_at": paid_at}, headers=h)
    p = (await client.post(f"/customers/{c['id']}/payments", json={
        "amount": "1000", "tariff_id": tariff["id"], "paid_at": paid_at, "confirm": True}, headers=h)).json()
    assert p["months"] == 6 and p["bonus_months"] == 2
    sub = next(x for x in (await client.get(f"/customers/{c['id']}/subscriptions", headers=h)).json()
               if not x["is_trial"])
    assert sub["months"] == 6 and sub["bonus_months"] == 2
    assert _dt(sub["ends_at"]).month == 9  # 6 paid + 2 free months from January 10
    # without a plan (bare months over the API) there is no plan bonus
    p2 = (await client.post(f"/customers/{c['id']}/payments", json={
        "amount": "200", "months": 1, "confirm": True}, headers=h)).json()
    assert p2["bonus_months"] == 0
    report = (await client.get("/reports/subscriptions?month=2026-01", headers=h)).json()
    assert report["bonus_months"] == 2 and report["bonus_payments"] == 1


async def test_delete_employee_moves_their_work(client, admin, sales):
    me, h = admin
    seller, hs = sales
    lead = (await client.post("/leads", json={"title": "Sotuvchiniki", "phone": "+992901119988"}, headers=hs)).json()
    task = (await client.post("/tasks", json={"title": "Sotuvchi vazifasi"}, headers=hs)).json()
    held = (await client.get(f"/users/{seller.id}/holdings", headers=h)).json()
    assert held["leads"] == 1 and held["tasks"] >= 1
    r = await client.delete(f"/users/{seller.id}", headers=h)
    assert r.status_code == 422 and r.json()["error"]["code"] == "reassign_required"
    assert (await client.delete(f"/users/{me.id}", headers=h)).json()["error"]["code"] == "self_delete"
    assert (await client.delete(f"/users/{seller.id}?reassign_to={seller.id}", headers=h)).status_code == 422
    assert (await client.delete(f"/users/{seller.id}?reassign_to={me.id}", headers=h)).status_code == 204
    assert (await client.get(f"/users/{seller.id}", headers=h)).status_code == 404
    assert (await client.get(f"/leads/{lead['id']}", headers=h)).json()["responsible_id"] == me.id
    async with SessionLocal() as db:
        from app.modules.crm.models import Task
        assert (await db.get(Task, task["id"])).responsible_id == me.id
    assert (await client.get("/auth/me", headers=hs)).status_code == 401  # their sessions are gone
    audit = (await client.get("/audit?action=user.delete", headers=h)).json()
    assert audit["items"][0]["entity_id"] == str(seller.id) or audit["items"][0]["entity_id"] == seller.id


async def test_last_superadmin_and_plain_admin_limits(client, admin, sales):
    me, h = admin
    _, hs = sales
    r = await client.delete(f"/users/{me.id}", headers=hs)
    assert r.status_code == 403


async def test_plan_price_and_bonus_come_from_settings_only(client, admin):
    _, h = admin
    tariff = (await client.post("/tariffs", json={"name": "3 oy", "months": 3, "bonus_months": 1, "price": "300"},
                                headers=h)).json()
    c = (await client.post("/customers", json={"business_name": "Qo'lda bonus", "phone": "+992900000778",
                                               "tariff_id": tariff["id"]}, headers=h)).json()
    paid_at = "2026-01-10T09:00:00+00:00"
    await client.patch(f"/customers/{c['id']}", json={"next_payment_at": paid_at}, headers=h)
    # a typed amount, months or bonus cannot change the plan: 300, 3 months, +1 free
    p = (await client.post(f"/customers/{c['id']}/payments", json={
        "amount": "5", "currency": tariff["currency"], "tariff_id": tariff["id"], "months": 12, "paid_at": paid_at,
        "bonus_months": 9, "confirm": True}, headers=h)).json()
    assert float(p["amount"]) == 300 and p["months"] == 3 and p["bonus_months"] == 1
    cust = (await client.get(f"/customers/{c['id']}", headers=h)).json()
    assert _dt(cust["next_payment_at"]).month == 5  # January 10 + 3 paid + 1 free
    # no price in that currency: refused, set it in Settings first
    other = "USD" if tariff["currency"] != "USD" else "UZS"
    r = await client.post(f"/customers/{c['id']}/payments", json={
        "amount": "10", "currency": other, "tariff_id": tariff["id"]}, headers=h)
    assert r.status_code == 422 and r.json()["error"]["code"] == "tariff_no_price"


async def test_extra_staff_accounts_cost_more(client, admin):
    _, h = admin
    t3 = (await client.post("/tariffs", json={"name": "3 oy", "months": 3, "bonus_months": 1,
                                             "prices": {"TJS": "900", "UZS": "900000"}, "price": "900", "currency": "TJS"},
                            headers=h)).json()
    c = (await client.post("/customers", json={"business_name": "Ko'p xodim", "currency": "TJS", "users_count": 3},
                           headers=h)).json()
    assert c["users_count"] == 3
    # 3 staff: the plan's own price
    prices = (await client.get(f"/customers/{c['id']}/plan-prices", params={"currency": "TJS"}, headers=h)).json()
    mine = next(x for x in prices if x["tariff_id"] == t3["id"])
    assert float(mine["total"]) == 900 and mine["extra_users"] == 0
    # 5 staff, no fee set: 2 extra x (900 / 3 months / 3 staff = 100 a month) x 3 paid months = +600
    await client.patch(f"/customers/{c['id']}", json={"users_count": 5}, headers=h)
    mine = next(x for x in (await client.get(f"/customers/{c['id']}/plan-prices", params={"currency": "TJS"}, headers=h)).json()
                if x["tariff_id"] == t3["id"])
    assert float(mine["per_user_month"]) == 100 and float(mine["extra"]) == 600 and float(mine["total"]) == 1500
    # a fee set in Settings wins: 2 x 50 x 3 = +300; the payment takes exactly that
    assert (await client.put("/settings/extra_user_prices", json={"value": {"TJS": "50", "UZS": ""}}, headers=h)).status_code == 200
    p = (await client.post(f"/customers/{c['id']}/payments", json={"amount": "1", "currency": "TJS", "tariff_id": t3["id"]},
                           headers=h)).json()
    assert float(p["amount"]) == 1200 and p["months"] == 3
    # the number of staff covered by the price is a setting too
    await client.put("/settings/users_included", json={"value": 5}, headers=h)
    mine = next(x for x in (await client.get(f"/customers/{c['id']}/plan-prices", params={"currency": "TJS"}, headers=h)).json()
                if x["tariff_id"] == t3["id"])
    assert float(mine["total"]) == 900
    bad = await client.put("/settings/extra_user_prices", json={"value": {"TJS": "-5"}}, headers=h)
    assert bad.status_code == 422
