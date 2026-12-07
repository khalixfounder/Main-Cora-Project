"""Team chat: employees write to each other inside Cora.

Every signed-in employee can write to every other active employee. A message is
read once the recipient opens the conversation.
"""

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field
from sqlalchemy import and_, case, func, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db import get_session, utcnow
from app.core.deps import Principal, get_principal
from app.core.errors import BusinessRuleError, NotFound
from app.modules.auth.models import User
from app.modules.chats.avatars import links as avatar_links
from app.modules.chats.models import StaffMessage

router = APIRouter(prefix="/chats/staff", tags=["chats"])


class StaffSendIn(BaseModel):
    text: str = Field(min_length=1, max_length=4000)


def _out(m: StaffMessage) -> dict:
    return {"id": m.id, "sender_id": m.sender_id, "recipient_id": m.recipient_id, "text": m.text,
            "created_at": m.created_at, "read_at": m.read_at}


def _pair(a: int, b: int):
    return or_(and_(StaffMessage.sender_id == a, StaffMessage.recipient_id == b),
               and_(StaffMessage.sender_id == b, StaffMessage.recipient_id == a))


@router.get("")
async def staff_chats(
    q: str | None = Query(None, max_length=200),
    principal: Principal = Depends(get_principal),
    session: AsyncSession = Depends(get_session),
) -> dict:
    """Every colleague, the ones you talk to most recently first (like Telegram)."""
    me = principal.id
    other = case((StaffMessage.sender_id == me, StaffMessage.recipient_id), else_=StaffMessage.sender_id)
    mine = or_(StaffMessage.sender_id == me, StaffMessage.recipient_id == me)
    last = (
        select(other.label("uid"), StaffMessage.text, StaffMessage.sender_id, StaffMessage.created_at)
        .where(mine).distinct(other).order_by(other, StaffMessage.created_at.desc(), StaffMessage.id.desc())
    ).subquery()
    unread = dict((await session.execute(
        select(StaffMessage.sender_id, func.count())
        .where(StaffMessage.recipient_id == me, StaffMessage.read_at.is_(None)).group_by(StaffMessage.sender_id)
    )).all())
    stmt = (
        select(User, last.c.text, last.c.sender_id, last.c.created_at)
        .outerjoin(last, last.c.uid == User.id)
        .where(User.is_active.is_(True), User.id != me)
    )
    if q and q.strip():
        p = f"%{q.strip()}%"
        stmt = stmt.where(or_(User.full_name.ilike(p), User.phone.ilike(p), User.email.ilike(p)))
    rows = (await session.execute(stmt.order_by(last.c.created_at.desc().nulls_last(), User.full_name))).all()
    pics = await avatar_links(session, [f"user:{u.id}" for u, *_ in rows])
    items = [{
        "user_id": u.id, "name": u.full_name, "avatar": pics.get(f"user:{u.id}"), "phone": u.phone, "is_superadmin": u.is_superadmin,
        "last_text": text, "last_mine": sender == me if sender else None, "last_at": at,
        "unread": unread.get(u.id, 0),
    } for u, text, sender, at in rows]
    return {"items": items, "total": len(items), "unread": sum(unread.values())}


@router.get("/unread")
async def staff_unread(principal: Principal = Depends(get_principal),
                       session: AsyncSession = Depends(get_session)) -> dict:
    n = await session.scalar(select(func.count()).select_from(StaffMessage).where(
        StaffMessage.recipient_id == principal.id, StaffMessage.read_at.is_(None)))
    return {"count": n or 0}


async def _colleague(session: AsyncSession, principal: Principal, user_id: int) -> User:
    if user_id == principal.id:
        raise BusinessRuleError("Write to a colleague", code="chat_self")
    user = await session.get(User, user_id)
    if user is None:
        raise NotFound("Employee not found")
    return user


@router.get("/{user_id}")
async def staff_messages(
    user_id: int,
    principal: Principal = Depends(get_principal),
    session: AsyncSession = Depends(get_session),
) -> dict:
    user = await _colleague(session, principal, user_id)
    rows = (await session.scalars(
        select(StaffMessage).where(_pair(principal.id, user.id))
        .order_by(StaffMessage.created_at.desc(), StaffMessage.id.desc()).limit(500)
    )).all()
    await session.execute(
        update(StaffMessage).where(StaffMessage.sender_id == user.id, StaffMessage.recipient_id == principal.id,
                                   StaffMessage.read_at.is_(None)).values(read_at=utcnow()))
    await session.commit()
    return {
        "user": {"id": user.id, "name": user.full_name,
                 "avatar": (await avatar_links(session, [f"user:{user.id}"])).get(f"user:{user.id}"), "phone": user.phone, "email": user.email,
                 "is_active": user.is_active, "is_superadmin": user.is_superadmin, "region": user.region},
        "messages": [_out(m) for m in reversed(rows)],
    }


@router.post("/{user_id}", status_code=201)
async def staff_send(
    user_id: int,
    data: StaffSendIn,
    principal: Principal = Depends(get_principal),
    session: AsyncSession = Depends(get_session),
) -> dict:
    user = await _colleague(session, principal, user_id)
    if not user.is_active:
        raise BusinessRuleError("This employee is blocked", code="chat_inactive")
    text = data.text.strip()
    if not text:
        raise BusinessRuleError("Empty message", code="chat_empty")
    m = StaffMessage(sender_id=principal.id, recipient_id=user.id, text=text)
    session.add(m)
    await session.commit()
    return _out(m)
