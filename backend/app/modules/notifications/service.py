from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.notifications.models import Notification


async def notify(
    session: AsyncSession,
    *,
    user_id: int,
    type: str,
    title: str,
    body: str | None = None,
    params: dict | None = None,
    entity_type: str | None = None,
    entity_id: int | None = None,
    dedupe_key: str | None = None,
) -> bool:
    """Queue a notification in the current transaction. Returns False if deduped."""
    if dedupe_key is None:
        session.add(
            Notification(
                user_id=user_id, type=type, title=title, body=body, params=params,
                entity_type=entity_type, entity_id=entity_id,
            )
        )
        return True
    stmt = (
        insert(Notification)
        .values(
            user_id=user_id, type=type, title=title, body=body, params=params,
            entity_type=entity_type, entity_id=entity_id, dedupe_key=dedupe_key,
        )
        .on_conflict_do_nothing(index_elements=["dedupe_key"])
        .returning(Notification.id)
    )
    return (await session.scalar(stmt)) is not None


async def notify_many(session: AsyncSession, user_ids, **kwargs) -> None:
    dedupe = kwargs.pop("dedupe_key", None)
    for uid in set(user_ids):
        await notify(session, user_id=uid, dedupe_key=f"{dedupe}:u{uid}" if dedupe else None, **kwargs)


async def unread_count(session: AsyncSession, user_id: int) -> int:
    from sqlalchemy import func

    return await session.scalar(
        select(func.count()).select_from(Notification).where(
            Notification.user_id == user_id, Notification.read_at.is_(None)
        )
    ) or 0
