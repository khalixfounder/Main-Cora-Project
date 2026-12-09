from tests.conftest import PASSWORD
"""Installation fee kept apart from the subscription, contracts with files, Excel only for admins."""
import io

from openpyxl import load_workbook

from tests.conftest import create_user, login


async def test_install_fee_is_separate_from_subscription(client, admin):
    _, h = admin
    c = (await client.post("/customers", json={"business_name": "Chorsu Market", "install_fee": "1500.50",
                                               "install_fee_currency": "USD"}, headers=h)).json()
    assert c["install_fee"] == "1500.50" and c["install_fee_currency"] == "USD"
    assert c["subscription_status"] == "trial"  # the 14-day demo still runs
    pays = (await client.get(f"/customers/{c['id']}/payments", headers=h)).json()
    assert len(pays) == 1 and pays[0]["kind"] == "installation" and pays[0]["status"] == "confirmed"
    again = (await client.get(f"/customers/{c['id']}", headers=h)).json()
    assert again["next_payment_at"] == c["next_payment_at"]  # the setup fee never moves the paid-until date
    only = (await client.get("/payments", params={"kind": "installation"}, headers=h)).json()
    assert only["total"] == 1
    # changed later to 0: the payment is cancelled, the answer "0" stays
    r = (await client.put(f"/customers/{c['id']}/install-fee", json={"amount": 0, "currency": "TJS"},
                          headers={**h, "X-Confirm-Password": PASSWORD})).json()
    assert r["install_fee"] == "0.00"
    assert (await client.get(f"/customers/{c['id']}/payments", headers=h)).json()[0]["status"] == "cancelled"
    assert (await client.put(f"/customers/{c['id']}/install-fee", json={"amount": -1, "currency": "TJS"},
                             headers=h)).status_code == 422


async def test_convert_asks_install_fee(client, admin):
    _, h = admin
    lead = (await client.post("/leads", json={"title": "Sharq", "phone": "+992901110000"}, headers=h)).json()
    r = await client.post(f"/leads/{lead['id']}/convert", json={"install_fee": 0, "install_fee_currency": "TJS"}, headers=h)
    cid = r.json()["customer_id"]
    c = (await client.get(f"/customers/{cid}", headers=h)).json()
    assert c["install_fee"] == "0.00" and (await client.get(f"/customers/{cid}/payments", headers=h)).json() == []


async def test_contract_with_file(client, admin):
    _, h = admin
    c = (await client.post("/customers", json={"business_name": "Bozor"}, headers=h)).json()
    files = {"file": ("shartnoma.pdf", b"%PDF-1.4 test", "application/pdf")}
    form = {"number": "A-17", "amount": "3 000,50", "currency": "UZS", "services": '["erp","training","Kassa apparati"]'}
    r = await client.post(f"/customers/{c['id']}/contracts", data=form, files=files, headers=h)
    assert r.status_code == 201, r.text
    k = r.json()
    assert k["amount"] == "3000.50" and k["services"] == ["erp", "training", "Kassa apparati"] and k["file_name"] == "shartnoma.pdf"
    got = await client.get(f"/customers/contracts/{k['id']}/file", headers=h)
    assert got.status_code == 200 and got.content == b"%PDF-1.4 test"
    bad = await client.post(f"/customers/{c['id']}/contracts", data={"number": "x"},
                            files={"file": ("virus.exe", b"MZ", "application/octet-stream")}, headers=h)
    assert bad.status_code == 422 and bad.json()["error"]["code"] == "file_type"
    assert (await client.post(f"/customers/{c['id']}/contracts", data={}, headers=h)).json()["error"]["code"] == "contract_empty"
    seller = await create_user("Sotuvchi", "s@cora.uz", roles=["sales"])
    hs = await login(client, "s@cora.uz")
    assert (await client.get(f"/customers/contracts/{k['id']}/file", headers=hs)).status_code == 404  # not theirs
    assert (await client.delete(f"/customers/contracts/{k['id']}", headers=h)).status_code == 204
    assert seller


async def test_excel_only_for_admins(client, admin):
    _, h = admin
    await client.post("/customers", json={"business_name": "Chorsu", "install_fee": 200, "install_fee_currency": "TJS"}, headers=h)
    r = await client.get("/export/all.xlsx", headers=h)
    assert r.status_code == 200 and r.headers["content-type"].startswith("application/vnd.openxmlformats")
    wb = load_workbook(io.BytesIO(r.content))
    assert wb.sheetnames[0] in ("Сводка", "Xulosa", "Summary", "Хулоса") and len(wb.sheetnames) >= 9
    ws = wb.worksheets[1]
    assert ws["A1"].value.startswith("CORA") and ws.freeze_panes == "B5" and ws.auto_filter.ref
    one = await client.get("/export/customers.xlsx", headers=h)
    assert one.status_code == 200
    await create_user("Rahbar", "m@cora.uz", roles=["manager"])
    hm = await login(client, "m@cora.uz")
    assert (await client.get("/export/all.xlsx", headers=hm)).status_code == 403
    assert (await client.get("/export/leads.csv", headers=hm)).status_code == 403
    audit = (await client.get("/audit", params={"category": "export"}, headers=h)).json()
    assert any(i["action"] == "export.all" for i in audit["items"])
