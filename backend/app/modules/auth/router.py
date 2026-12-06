import re

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy import delete, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db import get_session, utcnow
from app.core.deps import Principal, get_principal, require
from app.core.errors import AuthError, BusinessRuleError, Conflict, NotFound, PermissionDenied
from app.core.permissions import PERMISSIONS, SCOPES
from app.core.query import like, paginate
from app.core.schemas import Page, Pagination
from app.core.security import (
    create_access_token,
    create_refresh_token,
    decode_token,
    hash_password,
    verify_password,
)
from app.modules.audit.service import record, snapshot
from app.modules.auth import schemas as s
from app.modules.auth.models import (
    Permission,
    RefreshToken,
    Role,
    RolePermission,
    Team,
    User,
    UserRole,
)


def _phone_variants(value: str) -> list[str]:
    """A typed phone matches with or without spaces, dashes and the leading +."""
    v = value.strip()
    digits = re.sub(r"\D", "", v)
    out = {v}
    if digits:
        out |= {digits, "+" + digits}
    return list(out)


auth_router = APIRouter(prefix="/auth", tags=["auth"])
users_router = APIRouter(prefix="/users", tags=["users"])
teams_router = APIRouter(prefix="/teams", tags=["users"])
roles_router = APIRouter(tags=["roles"])


# --------------------------------------------------------------------- auth


async def _issue_tokens(session: AsyncSession, user: User) -> s.TokenPair:
    access, access_exp = create_access_token(user.id)
    refresh, jti, refresh_exp = create_refresh_token(user.id)
    session.add(RefreshToken(jti=jti, user_id=user.id, expires_at=refresh_exp))
    return s.TokenPair(access_token=access, refresh_token=refresh, access_expires_at=access_exp)


@auth_router.post("/login", response_model=s.TokenPair)
async def login(data: s.LoginIn, request: Request, session: AsyncSession = Depends(get_session)):
    login_value = data.login.strip()
    user = await session.scalar(
        select(User).where(or_(func.lower(User.email) == login_value.lower(), User.phone.in_(_phone_variants(login_value))))
    )
    if user is None or not verify_password(data.password, user.password_hash):
        raise AuthError("Invalid login or password", code="invalid_credentials")
    if not user.is_active:
        raise AuthError("User inactive", code="user_inactive")
    user.last_login_at = utcnow()
    tokens = await _issue_tokens(session, user)
    record(
        session,
        actor_id=user.id,
        action="auth.login",
        entity=user,
        meta={"ip": request.client.host if request.client else None},
    )
    await session.commit()
    return tokens


@auth_router.post("/refresh", response_model=s.TokenPair)
async def refresh(data: s.RefreshIn, session: AsyncSession = Depends(get_session)):
    payload = decode_token(data.refresh_token, "refresh")
    stored = await session.get(RefreshToken, payload["jti"], with_for_update=True)
    if stored is None or stored.revoked_at is not None:
        raise AuthError("Refresh token revoked", code="invalid_token")
    user = await session.get(User, stored.user_id)
    if user is None or not user.is_active:
        raise AuthError("User inactive", code="user_inactive")
    stored.revoked_at = utcnow()  # rotation: each refresh token works once
    tokens = await _issue_tokens(session, user)
    await session.commit()
    return tokens


@auth_router.post("/logout", status_code=204)
async def logout(data: s.RefreshIn, session: AsyncSession = Depends(get_session)):
    try:
        payload = decode_token(data.refresh_token, "refresh")
    except AuthError:
        return
    stored = await session.get(RefreshToken, payload["jti"])
    if stored and stored.revoked_at is None:
        stored.revoked_at = utcnow()
        await session.commit()


@auth_router.get("/me", response_model=s.MeOut)
async def me(principal: Principal = Depends(get_principal)):
    perms = (
        {code: ["all"] for code in PERMISSIONS}
        if principal.user.is_superadmin
        else principal.permissions()
    )
    return s.MeOut(user=s.UserOut.model_validate(principal.user), permissions=perms)


@auth_router.patch("/me", response_model=s.UserOut)
async def update_me(
    data: s.MeUpdate,
    principal: Principal = Depends(get_principal),
    session: AsyncSession = Depends(get_session),
):
    """Each user may change their own interface language."""
    user = await session.get(User, principal.id)
    if user is None:
        raise NotFound(code="invalid_user")
    user.language = data.language
    await session.commit()
    await session.refresh(user)
    return user


# -------------------------------------------------------------------- teams


@teams_router.get("", response_model=list[s.TeamOut])
async def list_teams(
    _: Principal = Depends(require("users.view")), session: AsyncSession = Depends(get_session)
):
    return (await session.scalars(select(Team).order_by(Team.name))).all()


@teams_router.post("", response_model=s.TeamOut, status_code=201)
async def create_team(
    data: s.TeamIn,
    principal: Principal = Depends(require("users.manage")),
    session: AsyncSession = Depends(get_session),
):
    if await session.scalar(select(Team).where(Team.name == data.name)):
        raise Conflict("Team exists", code="team_exists")
    team = Team(name=data.name)
    session.add(team)
    await session.flush()
    record(session, actor_id=principal.id, action="team.create", entity=team, after=snapshot(team))
    await session.commit()
    return team


# -------------------------------------------------------------------- users


async def _ensure_unique(session: AsyncSession, email, phone, exclude_id: int | None = None):
    conds = []
    if email:
        conds.append(func.lower(User.email) == email.lower())
    if phone:
        conds.append(User.phone == phone)
    if not conds:
        return
    stmt = select(User.id).where(or_(*conds))
    if exclude_id:
        stmt = stmt.where(User.id != exclude_id)
    if await session.scalar(stmt):
        raise Conflict("Email or phone already used", code="user_exists")


async def _set_roles(session: AsyncSession, user_id: int, role_ids: list[int]) -> list[int]:
    role_ids = sorted(set(role_ids))
    if role_ids:
        found = set((await session.scalars(select(Role.id).where(Role.id.in_(role_ids)))).all())
        missing = set(role_ids) - found
        if missing:
            raise NotFound("Role not found", code="role_not_found", details={"ids": sorted(missing)})
    await session.execute(delete(UserRole).where(UserRole.user_id == user_id))
    session.add_all([UserRole(user_id=user_id, role_id=r) for r in role_ids])
    return role_ids


async def _role_ids(session: AsyncSession, user_id: int) -> list[int]:
    return sorted((await session.scalars(select(UserRole.role_id).where(UserRole.user_id == user_id))).all())


@users_router.get("", response_model=Page[s.UserOut])
async def list_users(
    q: str | None = None,
    team_id: int | None = None,
    is_active: bool | None = None,
    page: Pagination = Depends(),
    _: Principal = Depends(require("users.view")),
    session: AsyncSession = Depends(get_session),
):
    stmt = select(User).order_by(User.full_name)
    if q:
        stmt = stmt.where(or_(User.full_name.ilike(like(q)), User.email.ilike(like(q)), User.phone.ilike(like(q))))
    if team_id is not None:
        stmt = stmt.where(User.team_id == team_id)
    if is_active is not None:
        stmt = stmt.where(User.is_active == is_active)
    return await paginate(session, stmt, page, s.UserOut)


@users_router.post("", response_model=s.UserDetail, status_code=201)
async def create_user(
    data: s.UserCreate,
    principal: Principal = Depends(require("users.manage")),
    session: AsyncSession = Depends(get_session),
):
    if data.role_ids and not principal.has("roles.manage"):
        raise PermissionDenied("Assigning roles needs roles.manage", details={"permission": "roles.manage"})
    await _ensure_unique(session, data.email, data.phone)
    user = User(
        full_name=data.full_name,
        email=data.email,
        phone=data.phone,
        password_hash=hash_password(data.password),
        team_id=data.team_id,
        region=data.region,
        tg_id=data.tg_id,
        language=data.language,
    )
    session.add(user)
    await session.flush()
    role_ids = await _set_roles(session, user.id, data.role_ids)
    record(
        session,
        actor_id=principal.id,
        action="user.create",
        entity=user,
        after={**snapshot(user), "role_ids": role_ids},
    )
    await session.commit()
    return s.UserDetail(**s.UserOut.model_validate(user).model_dump(), role_ids=role_ids)


async def _get_user(session: AsyncSession, user_id: int) -> User:
    user = await session.get(User, user_id)
    if user is None:
        raise NotFound("User not found")
    return user


@users_router.get("/{user_id}", response_model=s.UserDetail)
async def get_user(
    user_id: int,
    _: Principal = Depends(require("users.view")),
    session: AsyncSession = Depends(get_session),
):
    user = await _get_user(session, user_id)
    return s.UserDetail(**s.UserOut.model_validate(user).model_dump(), role_ids=await _role_ids(session, user.id))


@users_router.patch("/{user_id}", response_model=s.UserDetail)
async def update_user(
    user_id: int,
    data: s.UserUpdate,
    principal: Principal = Depends(require("users.manage")),
    session: AsyncSession = Depends(get_session),
):
    user = await _get_user(session, user_id)
    if user.is_superadmin and not principal.user.is_superadmin:
        raise PermissionDenied("Only a superadmin can edit a superadmin")
    changes = data.model_dump(exclude_unset=True)
    if user.id == principal.id and changes.get("is_active") is False:
        raise BusinessRuleError("You cannot deactivate yourself", code="self_deactivate")
    await _ensure_unique(session, changes.get("email"), changes.get("phone"), exclude_id=user.id)
    before = snapshot(user)
    password = changes.pop("password", None)
    for key, value in changes.items():
        setattr(user, key, value)
    if password:
        user.password_hash = hash_password(password)
    if changes.get("is_active") is False:
        await _revoke_all(session, user.id)
    record(session, actor_id=principal.id, action="user.update", entity=user, before=before, after=snapshot(user))
    if password:
        record(session, actor_id=principal.id, action="user.password_reset", entity=user)
    await session.commit()
    return s.UserDetail(**s.UserOut.model_validate(user).model_dump(), role_ids=await _role_ids(session, user.id))


async def _revoke_all(session: AsyncSession, user_id: int) -> None:
    tokens = await session.scalars(
        select(RefreshToken).where(RefreshToken.user_id == user_id, RefreshToken.revoked_at.is_(None))
    )
    now = utcnow()
    for t in tokens:
        t.revoked_at = now


@users_router.put("/{user_id}/roles", response_model=s.UserDetail)
async def set_user_roles(
    user_id: int,
    data: s.UserRolesIn,
    principal: Principal = Depends(require("roles.manage")),
    session: AsyncSession = Depends(get_session),
):
    user = await _get_user(session, user_id)
    before = await _role_ids(session, user.id)
    after = await _set_roles(session, user.id, data.role_ids)
    record(
        session,
        actor_id=principal.id,
        action="user.roles",
        entity=user,
        before={"role_ids": before},
        after={"role_ids": after},
    )
    await session.commit()
    return s.UserDetail(**s.UserOut.model_validate(user).model_dump(), role_ids=after)


# -------------------------------------------------------------------- roles


@roles_router.get("/permissions", response_model=list[s.PermissionOut])
async def list_permissions(
    _: Principal = Depends(get_principal), session: AsyncSession = Depends(get_session)
):
    return (await session.scalars(select(Permission).order_by(Permission.code))).all()


async def _role_out(session: AsyncSession, role: Role) -> s.RoleOut:
    grants = (await session.scalars(select(RolePermission).where(RolePermission.role_id == role.id))).all()
    count = await session.scalar(select(func.count()).select_from(UserRole).where(UserRole.role_id == role.id))
    return s.RoleOut(
        id=role.id,
        code=role.code,
        name=role.name,
        description=role.description,
        permissions=[s.Grant(code=g.permission_code, scope=g.scope, conditions=g.conditions or {}) for g in grants],
        user_count=count or 0,
    )


async def _replace_grants(session: AsyncSession, role_id: int, grants: list[s.Grant]) -> list[dict]:
    seen: dict[str, s.Grant] = {}
    for g in grants:
        if g.code not in PERMISSIONS:
            raise BusinessRuleError("Unknown permission", code="unknown_permission", details={"code": g.code})
        if g.scope not in SCOPES:
            raise BusinessRuleError("Unknown scope", code="unknown_scope", details={"scope": g.scope})
        seen[g.code] = g
    await session.execute(delete(RolePermission).where(RolePermission.role_id == role_id))
    session.add_all(
        [RolePermission(role_id=role_id, permission_code=g.code, scope=g.scope, conditions=g.conditions) for g in seen.values()]
    )
    return sorted(({"code": g.code, "scope": g.scope} for g in seen.values()), key=lambda x: x["code"])


@roles_router.get("/roles", response_model=list[s.RoleOut])
async def list_roles(
    _: Principal = Depends(require("users.view")), session: AsyncSession = Depends(get_session)
):
    roles = (await session.scalars(select(Role).order_by(Role.name))).all()
    return [await _role_out(session, r) for r in roles]


@roles_router.post("/roles", response_model=s.RoleOut, status_code=201)
async def create_role(
    data: s.RoleIn,
    principal: Principal = Depends(require("roles.manage")),
    session: AsyncSession = Depends(get_session),
):
    if await session.scalar(select(Role).where(Role.code == data.code)):
        raise Conflict("Role code exists", code="role_exists")
    role = Role(code=data.code, name=data.name, description=data.description)
    session.add(role)
    await session.flush()
    grants = await _replace_grants(session, role.id, data.permissions)
    record(session, actor_id=principal.id, action="role.create", entity=role, after={**snapshot(role), "permissions": grants})
    await session.commit()
    return await _role_out(session, role)


async def _get_role(session: AsyncSession, role_id: int) -> Role:
    role = await session.get(Role, role_id)
    if role is None:
        raise NotFound("Role not found", code="role_not_found")
    return role


@roles_router.patch("/roles/{role_id}", response_model=s.RoleOut)
async def update_role(
    role_id: int,
    data: s.RoleUpdate,
    principal: Principal = Depends(require("roles.manage")),
    session: AsyncSession = Depends(get_session),
):
    role = await _get_role(session, role_id)
    before = snapshot(role)
    for key, value in data.model_dump(exclude_unset=True).items():
        setattr(role, key, value)
    record(session, actor_id=principal.id, action="role.update", entity=role, before=before, after=snapshot(role))
    await session.commit()
    return await _role_out(session, role)


@roles_router.put("/roles/{role_id}/permissions", response_model=s.RoleOut)
async def set_role_permissions(
    role_id: int,
    grants: list[s.Grant],
    principal: Principal = Depends(require("roles.manage")),
    session: AsyncSession = Depends(get_session),
):
    role = await _get_role(session, role_id)
    before = (await _role_out(session, role)).permissions
    after = await _replace_grants(session, role.id, grants)
    record(
        session,
        actor_id=principal.id,
        action="role.permissions",
        entity=role,
        before={"permissions": sorted(({"code": g.code, "scope": g.scope} for g in before), key=lambda x: x["code"])},
        after={"permissions": after},
    )
    await session.commit()
    return await _role_out(session, role)


@roles_router.delete("/roles/{role_id}", status_code=204)
async def delete_role(
    role_id: int,
    principal: Principal = Depends(require("roles.manage")),
    session: AsyncSession = Depends(get_session),
    force: bool = Query(False, description="Delete even if users still hold the role"),
):
    role = await _get_role(session, role_id)
    count = await session.scalar(select(func.count()).select_from(UserRole).where(UserRole.role_id == role.id))
    if count and not force:
        raise BusinessRuleError("Role is assigned to users", code="role_in_use", details={"users": count})
    record(session, actor_id=principal.id, action="role.delete", entity=role, before=snapshot(role))
    await session.delete(role)
    await session.commit()
