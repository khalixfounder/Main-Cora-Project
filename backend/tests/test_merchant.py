"""Payme Merchant API and Click SHOP API: a customer pays a pending so'm payment and Cora confirms it."""
import base64
import hashlib


async def _pending(client, h, amount="350000"):
    c = (await client.post("/customers", json={"business_name": "Gateway shop", "currency": "UZS"}, headers=h)).json()
    p = (await client.post(f"/customers/{c['id']}/payments", json={"amount": amount, "currency": "UZS", "months": 1},
                           headers=h)).json()
    assert p["status"] == "pending"
    return c, p


def _paycom(key):
    return {"Authorization": "Basic " + base64.b64encode(f"Paycom:{key}".encode()).decode()}


async def rpc(client, method, params, key="payme-secret-1"):
    r = await client.post("/paylinks/payme", json={"id": 7, "method": method, "params": params}, headers=_paycom(key))
    assert r.status_code == 200
    return r.json()


async def test_payme_full_cycle_confirms_the_payment(client, admin):
    _, h = admin
    c, p = await _pending(client, h)
    r = await client.put("/paylinks/gateways/payme", json={"enabled": True, "config": {"merchant_id": "m1"},
                                                          "secrets": {"key": "payme-secret-1"}}, headers=h)
    assert r.status_code == 200, r.text
    acc = {"order_id": str(p["id"])}

    assert (await rpc(client, "CheckPerformTransaction", {"amount": 35000000, "account": acc}, key="wrong"))["error"]["code"] == -32504
    assert (await rpc(client, "CheckPerformTransaction", {"amount": 100, "account": acc}))["error"]["code"] == -31001
    assert (await rpc(client, "CheckPerformTransaction", {"amount": 35000000, "account": {"order_id": "999999"}}))["error"]["code"] == -31050
    assert (await rpc(client, "CheckPerformTransaction", {"amount": 35000000, "account": acc}))["result"] == {"allow": True}

    made = (await rpc(client, "CreateTransaction", {"id": "pm-1", "time": 1, "amount": 35000000, "account": acc}))["result"]
    assert made["state"] == 1
    again = (await rpc(client, "CreateTransaction", {"id": "pm-1", "time": 1, "amount": 35000000, "account": acc}))["result"]
    assert again["transaction"] == made["transaction"]
    other = await rpc(client, "CreateTransaction", {"id": "pm-2", "time": 1, "amount": 35000000, "account": acc})
    assert other["error"]["code"] == -31099  # one waiting transaction per order

    done = (await rpc(client, "PerformTransaction", {"id": "pm-1"}))["result"]
    assert done["state"] == 2 and done["perform_time"] > 0
    pay = (await client.get(f"/customers/{c['id']}/payments", headers=h)).json()[0]
    assert pay["status"] == "confirmed" and pay["provider"] == "payme"
    assert (await client.get(f"/customers/{c['id']}", headers=h)).json()["subscription_status"] == "active"
    assert (await rpc(client, "PerformTransaction", {"id": "pm-1"}))["result"]["state"] == 2  # idempotent
    # money already counted: Payme cannot take it back on its own
    assert (await rpc(client, "CancelTransaction", {"id": "pm-1", "reason": 5}))["error"]["code"] == -31007
    check = (await rpc(client, "CheckTransaction", {"id": "pm-1"}))["result"]
    assert check["state"] == 2
    st = (await rpc(client, "GetStatement", {"from": 0, "to": 10**14}))["result"]["transactions"]
    assert st[0]["id"] == "pm-1" and st[0]["account"]["order_id"] == str(p["id"])
    # the paid order is no longer open
    assert (await rpc(client, "CheckPerformTransaction", {"amount": 35000000, "account": acc}))["error"]["code"] == -31051
    assert (await rpc(client, "Nope", {}))["error"]["code"] == -32601


async def test_payme_cancel_before_perform(client, admin):
    _, h = admin
    c, p = await _pending(client, h, "1000")
    await client.put("/paylinks/gateways/payme", json={"enabled": True, "config": {"merchant_id": "m1"},
                                                      "secrets": {"key": "payme-secret-1"}}, headers=h)
    acc = {"order_id": str(p["id"])}
    await rpc(client, "CreateTransaction", {"id": "pm-9", "time": 1, "amount": 100000, "account": acc})
    r = (await rpc(client, "CancelTransaction", {"id": "pm-9", "reason": 3}))["result"]
    assert r["state"] == -1 and r["cancel_time"] > 0
    assert (await rpc(client, "PerformTransaction", {"id": "pm-9"}))["error"]["code"] == -31008
    assert (await client.get(f"/customers/{c['id']}/payments", headers=h)).json()[0]["status"] == "pending"


def _sign(f, secret, complete):
    parts = [f["click_trans_id"], f["service_id"], secret, f["merchant_trans_id"]]
    if complete:
        parts.append(f["merchant_prepare_id"])
    parts += [f["amount"], f["action"], f["sign_time"]]
    return hashlib.md5("".join(parts).encode()).hexdigest()


async def test_click_prepare_and_complete(client, admin):
    _, h = admin
    c, p = await _pending(client, h)
    r = await client.put("/paylinks/gateways/click", json={"enabled": True, "config": {"service_id": "11", "merchant_id": "22"},
                                                          "secrets": {"secret_key": "click-secret"}}, headers=h)
    assert r.status_code == 200, r.text
    f = {"click_trans_id": "555", "service_id": "11", "click_paydoc_id": "1", "merchant_trans_id": str(p["id"]),
         "amount": "350000.00", "action": "0", "error": "0", "error_note": "Success", "sign_time": "2026-12-10 10:00:00"}
    bad = (await client.post("/paylinks/click/prepare", data={**f, "sign_string": "0" * 32})).json()
    assert bad["error"] == -1
    wrong = {**f, "amount": "1.00"}
    assert (await client.post("/paylinks/click/prepare", data={**wrong, "sign_string": _sign(wrong, "click-secret", False)})).json()["error"] == -2
    prep = (await client.post("/paylinks/click/prepare", data={**f, "sign_string": _sign(f, "click-secret", False)})).json()
    assert prep["error"] == 0 and prep["merchant_prepare_id"]
    g = {**f, "action": "1", "merchant_prepare_id": str(prep["merchant_prepare_id"])}
    done = (await client.post("/paylinks/click/complete", data={**g, "sign_string": _sign(g, "click-secret", True)})).json()
    assert done["error"] == 0 and done["merchant_confirm_id"]
    pay = (await client.get(f"/customers/{c['id']}/payments", headers=h)).json()[0]
    assert pay["status"] == "confirmed" and pay["provider"] == "click"
    again = (await client.post("/paylinks/click/complete", data={**g, "sign_string": _sign(g, "click-secret", True)})).json()
    assert again["error"] == -4
