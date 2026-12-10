"""Idempotent seed: permission catalog, default roles, default pipeline, superadmin."""

from sqlalchemy import func, or_, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.permissions import DEFAULT_ROLES, PERMISSIONS
from app.core.security import hash_password
from app.modules.auth.models import Permission, Role, RolePermission, User
from app.modules.crm.models import Pipeline, PipelineStage
from app.modules.customers.models import Tariff

DEFAULT_PIPELINE = [
    ("Новый лид", "open", "#94a3b8"),
    ("Связались", "open", "#60a5fa"),
    ("Демо / встреча", "open", "#a78bfa"),
    ("КП отправлено", "open", "#f59e0b"),
    ("Продано", "won", "#22c55e"),
    ("Отказ", "lost", "#ef4444"),
]


async def sync_permissions(session: AsyncSession) -> None:
    for code, description in PERMISSIONS.items():
        stmt = insert(Permission).values(code=code, module=code.split(".")[0], description=description)
        await session.execute(
            stmt.on_conflict_do_update(index_elements=["code"], set_={"description": description, "module": stmt.excluded.module})
        )


async def seed_roles(session: AsyncSession) -> None:
    """Create default roles that do not exist yet; never overwrite edited ones."""
    for code, spec in DEFAULT_ROLES.items():
        if await session.scalar(select(Role.id).where(Role.code == code)):
            continue
        role = Role(code=code, name=spec["name"])
        session.add(role)
        await session.flush()
        session.add_all(
            [RolePermission(role_id=role.id, permission_code=p, scope=sc) for p, sc in spec["permissions"].items()]
        )


async def seed_pipeline(session: AsyncSession) -> None:
    if await session.scalar(select(func.count()).select_from(Pipeline)):
        return
    pipeline = Pipeline(name="Продажи", is_default=True, position=0)
    session.add(pipeline)
    await session.flush()
    for i, (name, kind, color) in enumerate(DEFAULT_PIPELINE):
        session.add(PipelineStage(pipeline_id=pipeline.id, name=name, kind=kind, color=color, position=i))


DEFAULT_TARIFF_MONTHS = (1, 3, 6, 9, 12)


async def seed_tariffs(session: AsyncSession) -> None:
    """Subscription periods after the free trial. Prices are set by the owner in Settings."""
    if await session.scalar(select(func.count()).select_from(Tariff)):
        return
    for i, months in enumerate(DEFAULT_TARIFF_MONTHS):
        session.add(Tariff(name=f"{months} мес.", months=months, price=0, currency="TJS", position=i))


async def seed_superadmin(session: AsyncSession) -> str | None:
    s = get_settings()
    if not s.superadmin_password or not (s.superadmin_email or s.superadmin_phone):
        return None
    conds = []
    if s.superadmin_email:
        conds.append(func.lower(User.email) == s.superadmin_email.lower())
    if s.superadmin_phone:
        conds.append(User.phone == s.superadmin_phone)
    owner = await session.scalar(select(User).where(or_(*conds)).order_by(User.id).limit(1))
    if owner is not None:
        # the main account from .env always stays a working superadmin (its password is left as he set it)
        owner.is_superadmin, owner.is_active = True, True
        return None
    session.add(
        User(
            full_name=s.superadmin_name,
            email=s.superadmin_email,
            phone=s.superadmin_phone,
            password_hash=hash_password(s.superadmin_password),
            is_superadmin=True,
        )
    )
    return s.superadmin_email or s.superadmin_phone


async def bootstrap(session: AsyncSession) -> dict:
    await sync_permissions(session)
    await session.flush()
    await seed_roles(session)
    await seed_pipeline(session)
    await seed_tariffs(session)
    created = await seed_superadmin(session)
    await session.commit()
    return {"superadmin_created": created}
