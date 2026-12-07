"""Profile photos: tap the round picture of a chat, lead, installation or employee and put a photo there.

The browser crops and shrinks the picture before sending it; here it is checked to be
a real JPEG, PNG or WebP image and stored like any chat file.
"""

import re

from fastapi import APIRouter, Depends, File, UploadFile
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db import get_session, utcnow
from app.core.deps import Principal, get_principal
from app.core.errors import BusinessRuleError, NotFound, PermissionDenied
from app.modules.audit.service import record
from app.modules.chats.models import Avatar
from app.modules.integrations import files

router = APIRouter(prefix="/avatars", tags=["chats"])
MAX_AVATAR = 3 * 1024 * 1024
SUBJECT_RE = re.compile(r"^(chat:[\w:.\-]{1,64}|lead:\d{1,12}|customer:\d{1,12}|user:\d{1,12})$")


def image_mime(data: bytes) -> str | None:
    """What the bytes really are, whatever the file claims to be."""
    if data[:3] == b"\xff\xd8\xff":
        return "image/jpeg"
    if data[:8] == b"\x89PNG\r\n\x1a\n":
        return "image/png"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"
    return None


async def links(session: AsyncSession, subjects: list[str]) -> dict[str, str]:
    """subject -> signed photo link, for the subjects that have one."""
    subjects = [s for s in set(subjects) if s]
    if not subjects:
        return {}
    rows = await session.execute(select(Avatar.subject, Avatar.file_key).where(Avatar.subject.in_(subjects)))
    return {subject: files.link(key) for subject, key in rows.all()}


async def _check(session: AsyncSession, principal: Principal, subject: str) -> None:
    if not SUBJECT_RE.match(subject):
        raise NotFound("Unknown picture", code="not_found")
    kind, _, ref = subject.partition(":")
    if kind == "chat":
        from app.modules.chats.router import _visible

        if not await session.scalar(select(_visible(ref, principal, write=True))):
            raise PermissionDenied("You can't change this chat", code="forbidden")
    elif kind == "lead":
        if not principal.has("leads.edit"):
            raise PermissionDenied("Needs leads.edit", details={"permission": "leads.edit"})
    elif kind == "customer":
        if not principal.has("customers.edit"):
            raise PermissionDenied("Needs customers.edit", details={"permission": "customers.edit"})
    elif kind == "user":
        if int(ref) != principal.id and not principal.has("users.manage"):
            raise PermissionDenied("Only your own photo", code="forbidden")


@router.put("/{subject}")
async def set_avatar(
    subject: str,
    file: UploadFile = File(...),
    principal: Principal = Depends(get_principal),
    session: AsyncSession = Depends(get_session),
) -> dict:
    await _check(session, principal, subject)
    data = await file.read(MAX_AVATAR + 1)
    if len(data) > MAX_AVATAR:
        raise files.FileTooLarge("The picture is larger than 3 MB")
    mime = image_mime(data)
    if mime is None:
        raise BusinessRuleError("Send a JPEG, PNG or WebP picture", code="bad_image")
    stored = await files.save(session, data, conversation_id=subject, kind="photo", mime=mime,
                              name=f"avatar.{mime.split('/')[1]}", direction="avatar", created_by_id=principal.id)
    row = await session.scalar(select(Avatar).where(Avatar.subject == subject))
    if row is None:
        row = Avatar(subject=subject, file_key=stored.key)
        session.add(row)
    row.file_key, row.updated_by_id, row.updated_at = stored.key, principal.id, utcnow()
    record(session, actor_id=principal.id, action="avatar.set", entity_type="avatar", entity_id=subject)
    await session.commit()
    return {"subject": subject, "url": files.link(stored.key)}


@router.delete("/{subject}", status_code=204)
async def remove_avatar(
    subject: str,
    principal: Principal = Depends(get_principal),
    session: AsyncSession = Depends(get_session),
):
    await _check(session, principal, subject)
    row = await session.scalar(select(Avatar).where(Avatar.subject == subject))
    if row is not None:
        await session.delete(row)
        record(session, actor_id=principal.id, action="avatar.remove", entity_type="avatar", entity_id=subject)
        await session.commit()
