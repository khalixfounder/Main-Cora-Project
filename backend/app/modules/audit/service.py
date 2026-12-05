from datetime import date, datetime
from decimal import Decimal
from enum import Enum

from sqlalchemy import inspect
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db import SessionLocal
from app.modules.audit.models import AuditLog

SECRET_FIELDS = {"password_hash"}


def jsonable(value):
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    if isinstance(value, Decimal):
        return str(value)
    if isinstance(value, Enum):
        return value.value
    return value


def snapshot(obj) -> dict:
    """Column values of an ORM object, safe to store as JSON."""
    mapper = inspect(obj).mapper
    return {
        attr.key: jsonable(getattr(obj, attr.key))
        for attr in mapper.column_attrs
        if attr.key not in SECRET_FIELDS
    }


def _diff(before: dict, after: dict) -> tuple[dict, dict]:
    keys = {k for k in set(before) | set(after) if before.get(k) != after.get(k)}
    keys.discard("updated_at")
    return {k: before.get(k) for k in keys}, {k: after.get(k) for k in keys}


def record(
    session: AsyncSession,
    *,
    actor_id: int | None,
    action: str,
    entity=None,
    entity_type: str | None = None,
    entity_id=None,
    before: dict | None = None,
    after: dict | None = None,
    meta: dict | None = None,
) -> AuditLog | None:
    """Add an audit row to the current transaction.

    For updates pass both snapshots; only changed keys are stored. An update
    that changes nothing is not recorded.
    """
    if entity is not None:
        entity_type = entity_type or entity.__tablename__
        entity_id = entity_id if entity_id is not None else getattr(entity, "id", None)
    if before is not None and after is not None:
        before, after = _diff(before, after)
        if not after and not before:
            return None
    row = AuditLog(
        actor_id=actor_id,
        action=action,
        entity_type=entity_type,
        entity_id=str(entity_id) if entity_id is not None else None,
        before=before,
        after=after,
        meta=meta or {},
    )
    session.add(row)
    return row


async def record_now(**kwargs) -> None:
    """Write an audit row in its own transaction (e.g. a denied request)."""
    async with SessionLocal() as session:
        record(session, **kwargs)
        await session.commit()
