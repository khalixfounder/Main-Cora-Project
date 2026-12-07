async def test_team_chat_between_employees(client, admin, sales):
    me, h = admin
    seller, hs = sales
    lst = (await client.get("/chats/staff", headers=h)).json()
    assert any(x["user_id"] == seller.id for x in lst["items"])
    assert all(x["user_id"] != me.id for x in lst["items"])
    r = await client.post(f"/chats/staff/{seller.id}", json={"text": "Salom, bugun 3 ta ustanovka bor"}, headers=h)
    assert r.status_code == 201, r.text
    assert (await client.get("/chats/staff/unread", headers=hs)).json()["count"] == 1
    top = (await client.get("/chats/staff", headers=hs)).json()["items"][0]
    assert top["user_id"] == me.id and top["unread"] == 1 and top["last_mine"] is False
    conv = (await client.get(f"/chats/staff/{me.id}", headers=hs)).json()
    assert [m["text"] for m in conv["messages"]] == ["Salom, bugun 3 ta ustanovka bor"]
    assert (await client.get("/chats/staff/unread", headers=hs)).json()["count"] == 0
    assert (await client.post(f"/chats/staff/{seller.id}", json={"text": "   "}, headers=hs)).status_code in (422,)
    assert (await client.post(f"/chats/staff/{seller.id}", json={"text": "o'zimga"}, headers=hs)).status_code == 422


async def test_chat_contacts_and_kinds(client, admin):
    _, h = admin
    lead = (await client.post("/leads", json={"title": "Chatsiz lid", "phone": "+992901113355"}, headers=h)).json()
    r = await client.get("/chats/contacts?kind=lead", headers=h)
    assert r.status_code == 200, r.text
    assert any(x["id"] == lead["id"] for x in r.json()["items"])
    new = (await client.get("/chats/contacts?kind=new", headers=h)).json()
    assert any(x["id"] == lead["id"] for x in new["items"])
    c = (await client.post("/customers", json={"business_name": "Chatsiz do'kon", "phone": "+992900001122"}, headers=h)).json()
    cust = (await client.get("/chats/contacts?kind=customer&q=Chatsiz", headers=h)).json()
    assert [x["id"] for x in cust["items"]] == [c["id"]]
    for kind in ("all", "new", "lead", "customer", "support"):
        assert (await client.get(f"/chats?kind={kind}", headers=h)).status_code == 200


async def test_new_employee_gets_a_welcome_from_the_founder(client, admin):
    me, h = admin
    roles = (await client.get("/roles", headers=h)).json()
    sales_role = next(r for r in roles if r["code"] == "sales")
    r = await client.post("/users", json={"full_name": "Yangi Xodim", "email": "yangi@cora.uz",
                                          "password": "Yangi-Xodim-Parol-2026!", "language": "uz", "role_ids": [sales_role["id"]]},
                          headers=h)
    assert r.status_code == 201, r.text
    from app.core.db import SessionLocal
    from sqlalchemy import select
    from app.modules.chats.models import StaffMessage
    async with SessionLocal() as db:
        m = (await db.scalars(select(StaffMessage).where(StaffMessage.recipient_id == r.json()["id"]))).one()
    assert m.sender_id == me.id
    assert "CORA" in m.text and "Sotuv menejeri" in m.text and me.full_name in m.text
