from datetime import datetime

from fastapi import APIRouter, Depends
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db import get_session, utcnow
from app.core.deps import Principal, get_principal
from app.core.errors import NotFound
from app.core.query import paginate
from app.core.schemas import ORMModel, Page, Pagination
from app.modules.notifications.models import Notification
from app.modules.notifications.service import unread_count

router = APIRouter(prefix="/notifications", tags=["notifications"])


class NotificationOut(ORMModel):
    id: int
    type: str
    title: str
    body: str | None
    params: dict | None = None
    entity_type: str | None
    entity_id: int | None
    read_at: datetime | None
    created_at: datetime


@router.get("", response_model=Page[NotificationOut])
async def my_notifications(
    unread: bool = False,
    page: Pagination = Depends(),
    principal: Principal = Depends(get_principal),
    session: AsyncSession = Depends(get_session),
):
    stmt = select(Notification).where(Notification.user_id == principal.id).order_by(Notification.id.desc())
    if unread:
        stmt = stmt.where(Notification.read_at.is_(None))
    return await paginate(session, stmt, page, NotificationOut)


@router.get("/unread-count")
async def my_unread_count(
    principal: Principal = Depends(get_principal), session: AsyncSession = Depends(get_session)
) -> dict:
    return {"count": await unread_count(session, principal.id)}


@router.post("/{notification_id}/read", status_code=204)
async def mark_read(
    notification_id: int,
    principal: Principal = Depends(get_principal),
    session: AsyncSession = Depends(get_session),
):
    n = await session.get(Notification, notification_id)
    if n is None or n.user_id != principal.id:
        raise NotFound()
    if n.read_at is None:
        n.read_at = utcnow()
        await session.commit()


@router.post("/read-all", status_code=204)
async def mark_all_read(
    principal: Principal = Depends(get_principal), session: AsyncSession = Depends(get_session)
):
    await session.execute(
        update(Notification)
        .where(Notification.user_id == principal.id, Notification.read_at.is_(None))
        .values(read_at=utcnow())
    )
    await session.commit()
