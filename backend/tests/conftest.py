import asyncio
import os

os.environ["DATABASE_URL"] = os.environ.get(
    "TEST_DATABASE_URL", "postgresql+asyncpg://cora:cora@localhost:5432/cora_test"
)
os.environ["DB_POOL"] = "null"
os.environ["SCHEDULER_ENABLED"] = "false"
os.environ["JWT_SECRET"] = "test-secret"
os.environ["BOT_WEBHOOK_SECRET"] = "bot-test-secret"
os.environ["RATE_LIMIT_PER_MINUTE"] = "0"
for key in ("SUPERADMIN_EMAIL", "SUPERADMIN_PHONE", "SUPERADMIN_PASSWORD"):
    os.environ.pop(key, None)

import pytest  # noqa: E402
import pytest_asyncio  # noqa: E402
from httpx import ASGITransport, AsyncClient  # noqa: E402
from sqlalchemy import select, text  # noqa: E402

from app.bootstrap import bootstrap  # noqa: E402
from app.core.db import SessionLocal, engine  # noqa: E402
from app.core.security import hash_password  # noqa: E402
from app.main import app  # noqa: E402
from app.models import Base, Role, RolePermission, User, UserRole  # noqa: E402

PASSWORD = "secret-pass-1"


@pytest.fixture(scope="session", autouse=True)
def schema():
    async def create():
        async with engine.begin() as conn:
            await conn.execute(text("CREATE EXTENSION IF NOT EXISTS pg_trgm"))
            await conn.run_sync(Base.metadata.drop_all)
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(create())
    yield


@pytest_asyncio.fixture(autouse=True)
async def clean_db(schema):
    tables = ", ".join(t.name for t in Base.metadata.sorted_tables)
    async with engine.begin() as conn:
        await conn.execute(text(f"TRUNCATE {tables} RESTART IDENTITY CASCADE"))
    async with SessionLocal() as session:
        await bootstrap(session)
    yield


@pytest_asyncio.fixture
async def client():
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test/api/v1") as c:
        yield c


async def create_user(
    full_name: str,
    email: str,
    *,
    superadmin: bool = False,
    roles: list[str] = (),
    grants: dict[str, str] | None = None,
    region: str | None = None,
    phone: str | None = None,
) -> User:
    """Make a user directly in the DB; `grants` builds a one-off role."""
    async with SessionLocal() as session:
        user = User(full_name=full_name, email=email, password_hash=hash_password(PASSWORD),
                    is_superadmin=superadmin, region=region, phone=phone)
        session.add(user)
        await session.flush()
        role_ids = list((await session.scalars(select(Role.id).where(Role.code.in_(list(roles))))).all())
        if grants:
            role = Role(code=f"custom_{user.id}", name=f"Custom {user.id}")
            session.add(role)
            await session.flush()
            session.add_all([RolePermission(role_id=role.id, permission_code=c, scope=sc) for c, sc in grants.items()])
            role_ids.append(role.id)
        session.add_all([UserRole(user_id=user.id, role_id=r) for r in role_ids])
        await session.commit()
        return user


async def login(client: AsyncClient, email: str) -> dict:
    r = await client.post("/auth/login", json={"login": email, "password": PASSWORD})
    assert r.status_code == 200, r.text
    # the owner confirms every change to money with his own password; tests send it along
    return {"Authorization": f"Bearer {r.json()['access_token']}", "X-Confirm-Password": PASSWORD}


@pytest_asyncio.fixture
async def admin(client):
    user = await create_user("Abdurahmon", "owner@cora.uz", superadmin=True)
    return user, await login(client, "owner@cora.uz")


@pytest_asyncio.fixture
async def sales(client):
    user = await create_user("Sotuvchi", "sales@cora.uz", roles=["sales"])
    return user, await login(client, "sales@cora.uz")
