from tests.conftest import create_user, login


async def _pipeline(client, h):
    return (await client.get("/pipelines", headers=h)).json()[0]


async def test_create_lead_defaults_and_notifies_responsible(client, admin, sales):
    _, h = admin
    seller, sh = sales
    r = await client.post(
        "/leads",
        json={"company": "Baraka Market", "phone": "+998901112233", "source": "call",
              "region": "Samarqand", "product_interest": "POS", "responsible_id": seller.id, "note": "Qo'ng'iroq qildi"},
        headers=h,
    )
    assert r.status_code == 201, r.text
    lead = r.json()
    pipeline = await _pipeline(client, h)
    assert lead["title"] == "Baraka Market"
    assert lead["pipeline_id"] == pipeline["id"]
    assert lead["stage_id"] == pipeline["stages"][0]["id"]
    assert lead["status"] == "open"

    notes = (await client.get("/notifications", headers=sh)).json()
    assert notes["total"] == 1
    assert notes["items"][0]["type"] == "lead.new"

    events = (await client.get(f"/leads/{lead['id']}/events", headers=h)).json()
    assert [e["type"] for e in events] == ["note", "created"]


async def test_lead_without_responsible_goes_to_creator(client, sales):
    seller, sh = sales
    r = await client.post("/leads", json={"contact_name": "Ali"}, headers=sh)
    assert r.json()["responsible_id"] == seller.id


async def test_sales_cannot_assign_to_others(client, admin, sales):
    _, sh = sales
    other = await create_user("Boshqa", "other@cora.uz", roles=["sales"])
    r = await client.post("/leads", json={"contact_name": "Ali", "responsible_id": other.id}, headers=sh)
    assert r.status_code == 403


async def test_own_scope_hides_other_leads(client, admin, sales):
    _, h = admin
    seller, sh = sales
    other = await create_user("Boshqa", "other@cora.uz", roles=["sales"])
    mine = (await client.post("/leads", json={"title": "Mine", "responsible_id": seller.id}, headers=h)).json()
    theirs = (await client.post("/leads", json={"title": "Theirs", "responsible_id": other.id}, headers=h)).json()

    listed = (await client.get("/leads", headers=sh)).json()
    assert [x["id"] for x in listed["items"]] == [mine["id"]]
    assert (await client.get(f"/leads/{theirs['id']}", headers=sh)).status_code == 404
    assert (await client.get("/leads", headers=h)).json()["total"] == 2


async def test_stage_change_sets_status_and_timeline(client, admin):
    _, h = admin
    pipeline = await _pipeline(client, h)
    lost = next(s for s in pipeline["stages"] if s["kind"] == "lost")
    lead = (await client.post("/leads", json={"title": "L"}, headers=h)).json()
    r = await client.patch(f"/leads/{lead['id']}", json={"stage_id": lost["id"], "lost_reason": "Qimmat"}, headers=h)
    assert r.json()["status"] == "lost"
    types = [e["type"] for e in (await client.get(f"/leads/{lead['id']}/events", headers=h)).json()]
    assert "stage_changed" in types


async def test_bulk_move_and_board(client, admin):
    _, h = admin
    pipeline = await _pipeline(client, h)
    second = pipeline["stages"][1]
    ids = [(await client.post("/leads", json={"title": f"L{i}"}, headers=h)).json()["id"] for i in range(3)]
    r = await client.post("/leads/bulk", json={"lead_ids": ids[:2], "action": "move_stage", "stage_id": second["id"]}, headers=h)
    assert r.json()["changed"] == 2
    board = (await client.get(f"/pipelines/{pipeline['id']}/board", headers=h)).json()
    totals = {c["stage"]["id"]: c["total"] for c in board["columns"]}
    assert totals[pipeline["stages"][0]["id"]] == 1
    assert totals[second["id"]] == 2


async def test_convert_lead_to_customer(client, admin):
    _, h = admin
    lead = (await client.post(
        "/leads", json={"company": "Oila Do'kon", "contact_name": "Vali", "phone": "+998907778899",
                        "region": "Buxoro", "product_interest": "ERP"}, headers=h,
    )).json()
    r = await client.post(f"/leads/{lead['id']}/convert", json={}, headers=h)
    assert r.status_code == 200, r.text
    customer = (await client.get(f"/customers/{r.json()['customer_id']}", headers=h)).json()
    assert customer["business_name"] == "Oila Do'kon"
    assert customer["owner_name"] == "Vali"
    assert customer["product"] == "ERP"
    assert customer["subscription_status"] == "trial"

    lead = (await client.get(f"/leads/{lead['id']}", headers=h)).json()
    assert lead["status"] == "won"
    assert lead["customer_id"] == customer["id"]
    again = await client.post(f"/leads/{lead['id']}/convert", json={}, headers=h)
    assert again.status_code == 409


async def test_pipeline_management(client, admin):
    _, h = admin
    r = await client.post(
        "/pipelines",
        json={"name": "Hamkorlar", "stages": [{"name": "Yangi"}, {"name": "Yutildi", "kind": "won"}]},
        headers=h,
    )
    assert r.status_code == 201
    p = r.json()
    open_stage = p["stages"][0]
    # The only open stage cannot be removed.
    assert (await client.delete(f"/pipeline-stages/{open_stage['id']}", headers=h)).status_code == 422
    rev = [s["id"] for s in reversed(p["stages"])]
    r = await client.put(f"/pipelines/{p['id']}/stages/order", json={"stage_ids": rev}, headers=h)
    assert [s["id"] for s in r.json()["stages"]] == rev


async def test_recurring_task(client, admin):
    _, h = admin
    lead = (await client.post("/leads", json={"title": "L"}, headers=h)).json()
    task = (await client.post(
        "/tasks", json={"title": "Qo'ng'iroq", "due_at": "2026-12-10T09:00:00+05:00", "lead_id": lead["id"],
                        "recurrence": "weekly"}, headers=h,
    )).json()
    r = (await client.post(f"/tasks/{task['id']}/complete", headers=h)).json()
    assert r["task"]["status"] == "done"
    assert r["next_task"]["due_at"].startswith("2026-12-17")
    types = [e["type"] for e in (await client.get(f"/leads/{lead['id']}/events", headers=h)).json()]
    assert {"task_created", "task_done"} <= set(types)


async def test_task_board_result_and_summary(client, admin):
    _, h = admin
    lead = (await client.post("/leads", json={"title": "Chorsu Savdo"}, headers=h)).json()
    late = (await client.post("/tasks", json={"title": "Qo'ng'iroq", "due_at": "2020-01-01T09:00:00+05:00",
                                               "lead_id": lead["id"]}, headers=h)).json()
    soon = (await client.post("/tasks", json={"title": "Uchrashuv", "due_at": "2099-01-01T09:00:00+05:00"}, headers=h)).json()
    assert late["lead_title"] is None  # names come with the list
    items = (await client.get("/tasks", params={"status": "overdue"}, headers=h)).json()["items"]
    assert [t["id"] for t in items] == [late["id"]] and items[0]["lead_title"] == "Chorsu Savdo"

    r = (await client.post(f"/tasks/{late['id']}/complete", json={"result": "  Kelishildi, ertaga keladi "}, headers=h)).json()
    assert r["task"]["result"] == "Kelishildi, ertaga keladi" and r["task"]["completed_by_id"]
    assert (await client.post(f"/tasks/{soon['id']}/complete", headers=h)).json()["task"]["result"] is None

    done = (await client.get("/tasks", params={"status": "done", "q": "kelishildi"}, headers=h)).json()["items"]
    assert [t["id"] for t in done] == [late["id"]]
    events = (await client.get(f"/leads/{lead['id']}/events", headers=h)).json()
    assert any(e["type"] == "task_done" and e["payload"].get("result") == "Kelishildi, ertaga keladi" for e in events)

    summary = (await client.get("/tasks/summary", headers=h)).json()
    assert summary["done"] == 2 and summary["done_week"] == 2 and summary["open"] == 0
    assert summary["on_time"] == 1 and summary["on_time_pct"] == 50
    assert summary["people"][0]["done"] == 2


async def test_global_search_respects_scope(client, admin, sales):
    _, h = admin
    seller, sh = sales
    await client.post("/leads", json={"title": "Chorsu Savdo", "phone": "+998901234567"}, headers=h)
    await client.post("/customers", json={"business_name": "Chorsu Market"}, headers=h)
    res = (await client.get("/search", params={"q": "chorsu"}, headers=h)).json()
    assert len(res["leads"]) == 1 and len(res["customers"]) == 1
    by_phone = (await client.get("/search", params={"q": "1234567"}, headers=h)).json()
    assert len(by_phone["leads"]) == 1
    # Sales user has own scope: the admin's records are not visible.
    res = (await client.get("/search", params={"q": "chorsu"}, headers=sh)).json()
    assert res["leads"] == [] and res["customers"] == []

    # Support tickets are found by name, problem or phone.
    from app.core.db import SessionLocal
    from app.modules.support.models import SupportTicket
    async with SessionLocal() as s:
        s.add(SupportTicket(conversation_id="s-1", title="Chorsu kassa", contact_name="Akmal", phone="+992901112233",
                            problem="Printer ishlamayapti"))
        await s.commit()
    assert [t["title"] for t in (await client.get("/search", params={"q": "printer"}, headers=h)).json()["tickets"]] == ["Akmal"]
    assert len((await client.get("/search", params={"q": "1112233"}, headers=h)).json()["tickets"]) == 1


async def test_call_operator_cannot_convert(client, admin):
    await create_user("Operator", "op@cora.uz", roles=["call_operator"])
    oh = await login(client, "op@cora.uz")
    lead = (await client.post("/leads", json={"title": "L"}, headers=oh)).json()
    assert (await client.post(f"/leads/{lead['id']}/convert", json={}, headers=oh)).status_code == 403


async def test_archive_and_delete_lead(client, admin, sales):
    _, h = admin
    _, sh = sales
    lead = (await client.post("/leads", json={"title": "O'chiriladi", "note": "izoh"}, headers=h)).json()
    await client.post("/tasks", json={"title": "Qo'ng'iroq", "due_at": "2026-12-10T09:00:00+05:00", "lead_id": lead["id"]}, headers=h)
    # Archive keeps it.
    assert (await client.delete(f"/leads/{lead['id']}", headers=h)).status_code == 204
    assert (await client.get(f"/leads/{lead['id']}", headers=h)).json()["archived_at"]
    # Sales has no delete right by default.
    assert (await client.delete(f"/leads/{lead['id']}", params={"permanent": "true"}, headers=sh)).status_code == 403
    # Permanent delete removes it with its history and tasks.
    assert (await client.delete(f"/leads/{lead['id']}", params={"permanent": "true"}, headers=h)).status_code == 204
    assert (await client.get(f"/leads/{lead['id']}", headers=h)).status_code == 404
    tasks = (await client.get("/tasks", headers=h)).json()
    assert all(t.get("lead_id") != lead["id"] for t in tasks.get("items", tasks))

    ids = [(await client.post("/leads", json={"title": f"B{i}"}, headers=h)).json()["id"] for i in range(2)]
    r = (await client.post("/leads/bulk", json={"lead_ids": ids, "action": "delete"}, headers=h)).json()
    assert r["changed"] == 2
    assert (await client.get(f"/leads/{ids[0]}", headers=h)).status_code == 404
