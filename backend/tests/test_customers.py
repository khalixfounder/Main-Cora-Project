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
    assert (await client.post(f"/payments/{p['id']}/confirm", headers=h)).status_code == 422


async def test_cancel_confirmed_payment_reverts_due_date(client, admin):
    _, h = admin
    tariff = await _tariff(client, h, months=1)
    c = (await client.post("/customers", json={"business_name": "B", "tariff_id": tariff["id"]}, headers=h)).json()
    trial_end = c["next_payment_at"]
    p = (await client.post(f"/customers/{c['id']}/payments", json={"amount": "300000", "confirm": True}, headers=h)).json()
    assert p["status"] == "confirmed"
    r = await client.post(f"/payments/{p['id']}/cancel", json={"reason": "Xato kiritildi"}, headers=h)
    assert r.status_code == 200
    c = (await client.get(f"/customers/{c['id']}", headers=h)).json()
    assert _dt(c["next_payment_at"]) == _dt(trial_end)


async def test_sales_cannot_confirm_payment(client, admin, sales):
    _, h = admin
    seller, sh = sales
    c = (await client.post("/customers", json={"business_name": "C"}, headers=sh)).json()
    assert c["attached_user_id"] == seller.id
    r = await client.post(f"/customers/{c['id']}/payments", json={"amount": "100", "confirm": True}, headers=sh)
    assert r.status_code == 403
    p = (await client.post(f"/customers/{c['id']}/payments", json={"amount": "100"}, headers=sh)).json()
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
    assert report["revenue"] == {"UZS": "1200000.00"}
    assert report["mrr"] == {"UZS": "200000.00"}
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
