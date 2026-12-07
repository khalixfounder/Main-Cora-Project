from dataclasses import dataclass, field

from fastapi import Depends, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from datetime import timedelta

from sqlalchemy import ColumnElement, false, or_, select, true, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db import SessionLocal, get_session, utcnow
from app.core.errors import AuthError, PermissionDenied
from app.core.security import decode_token
from app.modules.audit.service import record_now
from app.modules.auth.models import RolePermission, User, UserRole, UserSession

bearer = HTTPBearer(auto_error=False)

SCOPE_ORDER = {"own": 0, "team": 1, "region": 1, "all": 2}


@dataclass
class Principal:
    user: User
    grants: dict[str, set[str]] = field(default_factory=dict)
    sid: str | None = None

    @property
    def id(self) -> int:
        return self.user.id

    def has(self, code: str) -> bool:
        return self.user.is_superadmin or code in self.grants

    def scopes(self, code: str) -> set[str]:
        if self.user.is_superadmin:
            return {"all"}
        return self.grants.get(code, set())

    def permissions(self) -> dict[str, list[str]]:
        return {code: sorted(s, key=SCOPE_ORDER.get) for code, s in self.grants.items()}


async def load_grants(session: AsyncSession, user_id: int) -> dict[str, set[str]]:
    # Read on every request, so a role change applies at once (TZ 4: within 1 minute).
    rows = await session.execute(
        select(RolePermission.permission_code, RolePermission.scope)
        .join(UserRole, UserRole.role_id == RolePermission.role_id)
        .where(UserRole.user_id == user_id)
    )
    grants: dict[str, set[str]] = {}
    for code, scope in rows:
        grants.setdefault(code, set()).add(scope)
    return grants


# While the 2FA policy wants a Telegram code and the user has no Telegram linked, only these work:
# enough to see who they are, change their language and link Telegram — nothing with company data.
LINK_ONLY = ("/auth/me", "/auth/telegram/link", "/auth/telegram/link/status", "/auth/security")


async def get_principal(
    request: Request,
    creds: HTTPAuthorizationCredentials | None = Depends(bearer),
    session: AsyncSession = Depends(get_session),
) -> Principal:
    if creds is None:
        raise AuthError()
    payload = decode_token(creds.credentials, "access")
    sid = payload.get("sid")
    if sid:
        us = await session.get(UserSession, sid)
        if us is None or us.revoked_at is not None or str(us.user_id) != str(payload["sub"]):
            raise AuthError("Session ended", code="session_revoked")
        if utcnow() - us.last_seen_at > SEEN_EVERY:
            await _touch(sid)
    user = await session.get(User, int(payload["sub"]))
    if user is None or not user.is_active:
        raise AuthError("User inactive", code="user_inactive")
    if not user.tg_id and not request.url.path.endswith(LINK_ONLY):
        from app.modules.auth.security import policy_blocked

        if await policy_blocked(session, user):
            raise PermissionDenied("Link your Telegram to the Cora bot first", code="telegram_required")
    return Principal(user=user, grants=await load_grants(session, user.id), sid=sid)


SEEN_EVERY = timedelta(minutes=5)


async def _touch(sid: str) -> None:
    """Last activity of a device, written apart from the request (GETs never commit)."""
    async with SessionLocal() as s:
        await s.execute(update(UserSession).where(UserSession.id == sid).values(last_seen_at=utcnow()))
        await s.commit()


def require(code: str):
    """Dependency: the caller must hold `code`; otherwise 403 + audit row."""

    async def dependency(request: Request, principal: Principal = Depends(get_principal)) -> Principal:
        if not principal.has(code):
            await record_now(
                actor_id=principal.id,
                action="access.denied",
                meta={"permission": code, "method": request.method, "path": request.url.path},
            )
            raise PermissionDenied(f"Missing permission {code}", details={"permission": code})
        return principal

    return dependency


def scope_filter(
    principal: Principal,
    code: str,
    owner_col,
    region_col=None,
) -> ColumnElement[bool]:
    """SQL condition limiting rows to what the caller's scope allows."""
    scopes = principal.scopes(code)
    if "all" in scopes:
        return true()
    user = principal.user
    conds = []
    if "own" in scopes:
        conds.append(owner_col == user.id)
    if "team" in scopes and user.team_id is not None:
        conds.append(owner_col.in_(select(User.id).where(User.team_id == user.team_id)))
    if "region" in scopes and user.region and region_col is not None:
        conds.append(region_col == user.region)
    return or_(*conds) if conds else false()
