"""Team chat: employees write to each other inside Cora.

Every signed-in employee can write to every other active employee. A message is
read once the recipient opens the conversation. Besides text: photos, videos, voice
messages, files and map pins, written like bot chat lines ("[photo] caption").
"""

from fastapi import APIRouter, Depends, File, Form, Query, UploadFile
from pydantic import BaseModel, Field, model_validator
from sqlalchemy import and_, case, func, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db import get_session, utcnow
from app.core.deps import Principal, get_principal
from app.core.errors import BusinessRuleError, NotFound
from app.modules.auth.models import User
from app.modules.chats.avatars import links as avatar_links
from app.modules.chats.models import StaffMessage
from app.modules.integrations import files
from app.modules.integrations.models import BotFile

router = APIRouter(prefix="/chats/staff", tags=["chats"])


class StaffSendIn(BaseModel):
    text: str = Field(min_length=1, max_length=4000)


class Point(BaseModel):
    lat: float = Field(ge=-90, le=90)
    lng: float = Field(ge=-180, le=180)


class StaffLineIn(BaseModel):
    """What the chat composer sends: text, or a map pin with an optional caption."""
    text: str | None = Field(default=None, max_length=4000)
    location: Point | None = None

    @model_validator(mode="after")
    def _something(self):
        if not (self.text and self.text.strip()) and self.location is None:
            raise ValueError("text or location is required")
        return self


def _out(m: StaffMessage) -> dict:
    return {"id": m.id, "sender_id": m.sender_id, "recipient_id": m.recipient_id, "text": m.text,
            "file_key": m.file_key, "created_at": m.created_at, "read_at": m.read_at}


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
    from app.modules.hr.models import Employee

    emp = await session.scalar(select(Employee).where(Employee.user_id == user.id))
    return {
        "user": {"id": user.id, "name": user.full_name,
                 "avatar": (await avatar_links(session, [f"user:{user.id}"])).get(f"user:{user.id}"), "phone": user.phone, "email": user.email,
                 "is_active": user.is_active, "is_superadmin": user.is_superadmin, "region": user.region,
                 "tg_linked": bool(user.tg_id), "last_login_at": user.last_login_at,
                 "position": emp.position if emp else None, "department": emp.department if emp else None},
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


def _conv_id(a: int, b: int) -> str:
    lo, hi = sorted((a, b))
    return f"staff:{lo}-{hi}"


@router.get("/{user_id}/messages")
async def staff_lines(
    user_id: int,
    principal: Principal = Depends(get_principal),
    session: AsyncSession = Depends(get_session),
) -> list[dict]:
    """The conversation as chat lines (the same shape as bot chats); opening it marks it read."""
    user = await _colleague(session, principal, user_id)
    rows = list(reversed((await session.scalars(
        select(StaffMessage).where(_pair(principal.id, user.id))
        .order_by(StaffMessage.created_at.desc(), StaffMessage.id.desc()).limit(1000)
    )).all()))
    await session.execute(
        update(StaffMessage).where(StaffMessage.sender_id == user.id, StaffMessage.recipient_id == principal.id,
                                   StaffMessage.read_at.is_(None)).values(read_at=utcnow()))
    await session.commit()
    keys = {m.file_key for m in rows if m.file_key}
    found = {f.key: f for f in await session.scalars(select(BotFile).where(BotFile.key.in_(keys)))} if keys else {}
    return [{
        "id": m.id, "role": "staff" if m.sender_id == principal.id else "user", "text": m.text, "sent_at": m.created_at,
        "author": None, "who": "staff" if m.sender_id == principal.id else "client", "seen": m.read_at is not None,
        "file": files.info(found[m.file_key]) if m.file_key in found else None,
    } for m in rows]


async def _writable(session: AsyncSession, principal: Principal, user_id: int) -> User:
    user = await _colleague(session, principal, user_id)
    if not user.is_active:
        raise BusinessRuleError("This employee is blocked", code="chat_inactive")
    return user


@router.post("/{user_id}/send", status_code=201)
async def staff_send_line(
    user_id: int,
    data: StaffLineIn,
    principal: Principal = Depends(get_principal),
    session: AsyncSession = Depends(get_session),
) -> dict:
    user = await _writable(session, principal, user_id)
    caption = (data.text or "").strip()
    if data.location:
        text = f"[location] {data.location.lat:.6f},{data.location.lng:.6f}" + (f"\n{caption}" if caption else "")
    else:
        text = caption
    m = StaffMessage(sender_id=principal.id, recipient_id=user.id, text=text)
    session.add(m)
    await session.commit()
    return _out(m)


@router.post("/{user_id}/files", status_code=201)
async def staff_send_file(
    user_id: int,
    file: UploadFile = File(...),
    caption: str | None = Form(None, max_length=1000),
    kind: str | None = Form(None, pattern="^(voice|document|auto)$"),
    principal: Principal = Depends(get_principal),
    session: AsyncSession = Depends(get_session),
) -> dict:
    """A photo, video, voice message or file to a colleague (up to 20 MB)."""
    user = await _writable(session, principal, user_id)
    data = await file.read(files.MAX_SIZE + 1)
    mime = files.guess_mime(file.filename, file.content_type)
    k = files.kind_for(mime, file.filename, kind if kind != "auto" else None)
    row = await files.save(session, data, conversation_id=_conv_id(principal.id, user.id), kind=k, mime=mime,
                           name=file.filename, direction="out", created_by_id=principal.id)
    body = (caption or "").strip()
    m = StaffMessage(sender_id=principal.id, recipient_id=user.id, text=f"[{row.kind}] {body}".rstrip(), file_key=row.key)
    session.add(m)
    await session.commit()
    return _out(m)
