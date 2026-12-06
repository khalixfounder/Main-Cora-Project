from sqlalchemy import select

from app.core.db import SessionLocal
from app.modules.audit.models import AuditLog
from tests.conftest import PASSWORD, create_user, login


async def test_login_me_and_refresh_rotation(client, admin):
    r = await client.post("/auth/login", json={"login": "owner@cora.uz", "password": PASSWORD})
    tokens = r.json()

    me = await client.get("/auth/me", headers={"Authorization": f"Bearer {tokens['access_token']}"})
    assert me.status_code == 200
    assert me.json()["user"]["is_superadmin"] is True
    assert me.json()["permissions"]["roles.manage"] == ["all"]

    r1 = await client.post("/auth/refresh", json={"refresh_token": tokens["refresh_token"]})
    assert r1.status_code == 200
    # Each refresh token works once.
    r2 = await client.post("/auth/refresh", json={"refresh_token": tokens["refresh_token"]})
    assert r2.status_code == 401


async def test_bad_password_and_missing_token(client, admin):
    r = await client.post("/auth/login", json={"login": "owner@cora.uz", "password": "wrong"})
    assert r.status_code == 401
    assert r.json()["error"]["code"] == "invalid_credentials"
    assert (await client.get("/auth/me")).status_code == 401


async def test_denied_request_returns_403_and_is_audited(client, sales):
    user, headers = sales
    r = await client.post("/roles", json={"code": "x", "name": "X"}, headers=headers)
    assert r.status_code == 403
    async with SessionLocal() as s:
        row = await s.scalar(select(AuditLog).where(AuditLog.action == "access.denied"))
    assert row.actor_id == user.id
    assert row.meta["permission"] == "roles.manage"


async def test_superadmin_creates_role_and_change_applies_immediately(client, admin):
    _, h = admin
    role = (await client.post(
        "/roles",
        json={"code": "reporter", "name": "Reporter", "permissions": [{"code": "reports.view", "scope": "all"}]},
        headers=h,
    )).json()
    user = (await client.post(
        "/users",
        json={"full_name": "Hisobotchi", "email": "rep@cora.uz", "password": PASSWORD, "role_ids": [role["id"]]},
        headers=h,
    )).json()
    assert user["role_ids"] == [role["id"]]

    uh = await login(client, "rep@cora.uz")
    assert (await client.get("/reports/leads", headers=uh)).status_code == 200
    assert (await client.get("/customers", headers=uh)).status_code == 403

    # Grant customers.view: the same access token works at once.
    r = await client.put(
        f"/roles/{role['id']}/permissions",
        json=[{"code": "reports.view", "scope": "all"}, {"code": "customers.view", "scope": "all"}],
        headers=h,
    )
    assert r.status_code == 200
    assert (await client.get("/customers", headers=uh)).status_code == 200


async def test_users_manage_cannot_hand_out_roles(client):
    await create_user("HR", "hr@cora.uz", grants={"users.manage": "all", "users.view": "all"})
    h = await login(client, "hr@cora.uz")
    r = await client.post(
        "/users",
        json={"full_name": "A", "email": "a@cora.uz", "password": PASSWORD, "role_ids": [1]},
        headers=h,
    )
    assert r.status_code == 403
    r = await client.post("/users", json={"full_name": "A", "email": "a@cora.uz", "password": PASSWORD}, headers=h)
    assert r.status_code == 201


async def test_unknown_permission_rejected(client, admin):
    _, h = admin
    r = await client.post(
        "/roles", json={"code": "bad", "name": "Bad", "permissions": [{"code": "nope.view"}]}, headers=h
    )
    assert r.status_code == 422
    assert r.json()["error"]["code"] == "unknown_permission"


async def test_deactivated_user_loses_access(client, admin):
    _, h = admin
    user = await create_user("Ketgan", "gone@cora.uz", roles=["sales"])
    uh = await login(client, "gone@cora.uz")
    assert (await client.patch(f"/users/{user.id}", json={"is_active": False}, headers=h)).status_code == 200
    assert (await client.get("/auth/me", headers=uh)).status_code == 401


async def test_user_sets_own_language(client, sales):
    _, headers = sales
    r = await client.patch("/auth/me", json={"language": "tg"}, headers=headers)
    assert r.status_code == 200
    assert r.json()["language"] == "tg"
    me = await client.get("/auth/me", headers=headers)
    assert me.json()["user"]["language"] == "tg"
    bad = await client.patch("/auth/me", json={"language": "de"}, headers=headers)
    assert bad.status_code == 422


async def test_login_by_phone_with_spaces(client):
    from tests.conftest import create_user
    await create_user("Phone User", "phone@cora.uz", phone="+992901234567")
    r = await client.post("/auth/login", json={"login": "+992 90 123 45 67", "password": PASSWORD})
    assert r.status_code == 200
