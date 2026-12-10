"""Undoing money needs the person's own sign-in password, typed again.

The web client sends it in the X-Confirm-Password header as "b64:" + base64(utf-8), so passwords in any
script survive HTTP headers. Wrong tries count like failed sign-ins and lock this check for a while.
"""
import base64
import binascii

from fastapi import Depends, Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db import get_session
from app.core.deps import Principal, get_principal
from app.core.errors import AppError, BusinessRuleError
from app.core.security import verify_password
from app.modules.auth.models import User

HEADER = "X-Confirm-Password"


class PasswordRequired(AppError):
    status_code = 428
    code = "password_required"


def _read(request: Request) -> str | None:
    raw = request.headers.get(HEADER)
    if not raw:
        return None
    if raw.startswith("b64:"):
        try:
            return base64.b64decode(raw[4:], validate=True).decode("utf-8")
        except (binascii.Error, UnicodeDecodeError):
            return ""
    return raw


async def check_own_password(session: AsyncSession, principal: Principal, password: str | None,
                             ip: str | None = None, ua: str | None = None) -> None:
    from app.modules.auth import security as sec  # noqa: PLC0415 (auth imports core)

    if not password:
        raise PasswordRequired("Type your password to confirm", details={})
    key = f"confirm:{principal.id}"
    wait = await sec.lock_state(session, key, None)
    if wait:
        raise BusinessRuleError("Too many wrong passwords", code="password_locked", details={"seconds": wait})
    user = await session.get(User, principal.id)
    if not user or not verify_password(password, user.password_hash):
        await sec.note_attempt(key, principal.id, ip, ua, False, "bad_password")
        raise PasswordRequired("Wrong password", code="bad_password", details={})
    await sec.note_attempt(key, principal.id, ip, ua, True, "confirm")


async def password_confirmed(request: Request, principal: Principal = Depends(get_principal),
                             session: AsyncSession = Depends(get_session)) -> None:
    """Dependency: the request carries the caller's correct password, or it stops here."""
    if getattr(request.state, "approved", None):
        return  # the owner approved exactly this request (and typed his password, or pressed it in his Telegram)
    ip = request.client.host if request.client else None
    await check_own_password(session, principal, _read(request), ip, request.headers.get("user-agent", "")[:300])
