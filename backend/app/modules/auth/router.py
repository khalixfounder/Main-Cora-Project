import re
import secrets
from datetime import timedelta

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy import delete, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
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
from app.modules.notifications.service import notify
from app.modules.settings.service import get_value
from app.modules.auth import schemas as s
from app.modules.auth import security as sec
from app.modules.auth.models import (
    LoginAttempt,
    LoginChallenge,
    UserSession,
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


async def _issue_tokens(session: AsyncSession, user: User, sid: str | None = None) -> s.TokenPair:
    access, access_exp = create_access_token(user.id, sid)
    refresh, jti, refresh_exp = create_refresh_token(user.id)
    session.add(RefreshToken(jti=jti, user_id=user.id, expires_at=refresh_exp, session_id=sid))
    return s.TokenPair(access_token=access, refresh_token=refresh, access_expires_at=access_exp)


_DUMMY_HASH = hash_password("cora-timing-equalizer")


async def _finish_login(session: AsyncSession, user: User, ip: str | None, ua: str | None, twofa: bool) -> s.LoginOut:
    """Open a device session, warn about a new device, hand out tokens."""
    new_device = await sec.is_new_device(session, user.id, ip, ua)
    us = sec.new_session(session, user, ip, ua, twofa)
    await session.flush()
    user.last_login_at = utcnow()
    tokens = await _issue_tokens(session, user, us.id)
    session.add(LoginAttempt(login=(user.email or user.phone or str(user.id)).lower()[:254], user_id=user.id, ip=ip,
                             user_agent=ua, success=True, reason="ok"))
    record(session, actor_id=user.id, action="auth.login", entity=user,
           meta={"ip": ip, "device": sec.device_name(ua), "twofa": twofa, "new_device": new_device})
    if new_device:
        await notify(session, user_id=user.id, type="security.new_device", title="Новый вход в Cora",
                     body=f"{sec.device_name(ua)} · {ip or '?'}", params={"device": sec.device_name(ua), "ip": ip or "?"},
                     entity_type="user", entity_id=user.id)
        sec.tg_message(session, user, sec.NEW_DEVICE_TEXTS, device=sec.device_name(ua), ip=ip or "?")
    await session.commit()
    return s.LoginOut(**tokens.model_dump())


@auth_router.post("/login", response_model=s.LoginOut)
async def login(data: s.LoginIn, request: Request, session: AsyncSession = Depends(get_session)):
    ip, ua = sec.client_info(request)
    login_value = data.login.strip()
    key = login_value.lower()[:254]
    wait = await sec.lock_state(session, key, ip)
    if wait:
        await sec.note_attempt(key, None, ip, ua, False, "locked")
        raise sec.TooManyAttempts("Too many attempts, try again later", details={"retry_after": wait})
    user = await session.scalar(
        select(User).where(or_(func.lower(User.email) == key, User.phone.in_(_phone_variants(login_value))))
    )
    if user is None:
        verify_password(data.password, _DUMMY_HASH)  # same time whether or not the login exists
    if user is None or not verify_password(data.password, user.password_hash):
        await sec.note_attempt(key, user.id if user else None, ip, ua, False, "bad_password")
        raise AuthError("Invalid login or password", code="invalid_credentials")
    if not user.is_active:
        await sec.note_attempt(key, user.id, ip, ua, False, "inactive")
        raise AuthError("User inactive", code="user_inactive")
    if await sec.needs_code(session, user):
        ch = await sec.start_challenge(session, user, ip, ua)
        session.add(LoginAttempt(login=key, user_id=user.id, ip=ip, user_agent=ua, success=False, reason="2fa_sent"))
        await session.commit()
        return s.LoginOut(twofa={"challenge": ch.id, "via": "telegram", "hint": sec.tg_hint(user),
                                 "expires_at": ch.expires_at.isoformat()})
    return await _finish_login(session, user, ip, ua, twofa=False)


@auth_router.get("/options")
async def login_options(session: AsyncSession = Depends(get_session)) -> dict:
    """What the sign-in page may show before anyone is signed in (the Google button's Client ID is public)."""
    return {"google_client_id": (await get_value(session, "google_client_id")) or None}


@auth_router.post("/google", response_model=s.LoginOut)
async def login_google(data: s.GoogleIn, request: Request, session: AsyncSession = Depends(get_session)):
    from app.modules.auth import google

    ip, ua = sec.client_info(request)
    client_id = await get_value(session, "google_client_id")
    if not client_id:
        raise AuthError("Google sign-in is off", code="google_off")
    try:
        email = await google.verify(data.credential, client_id)
    except google.GoogleTokenError as exc:
        await sec.note_attempt("google", None, ip, ua, False, f"google_{exc}"[:32])
        raise AuthError("Google could not confirm this account", code="google_invalid") from exc
    user = await session.scalar(select(User).where(func.lower(User.email) == email))
    if user is None:
        await sec.note_attempt(email[:254], None, ip, ua, False, "google_no_account")
        raise AuthError("No Cora login has this Google e-mail", code="google_no_account")
    if not user.is_active:
        await sec.note_attempt(email[:254], user.id, ip, ua, False, "inactive")
        raise AuthError("User inactive", code="user_inactive")
    if await sec.needs_code(session, user):
        ch = await sec.start_challenge(session, user, ip, ua)
        session.add(LoginAttempt(login=email[:254], user_id=user.id, ip=ip, user_agent=ua, success=False, reason="2fa_sent"))
        await session.commit()
        return s.LoginOut(twofa={"challenge": ch.id, "via": "telegram", "hint": sec.tg_hint(user),
                                 "expires_at": ch.expires_at.isoformat()})
    return await _finish_login(session, user, ip, ua, twofa=False)


async def _challenge(session: AsyncSession, cid: str, purpose: str = "login") -> tuple[LoginChallenge, User]:
    ch = await session.get(LoginChallenge, cid, with_for_update=True)
    if (ch is None or ch.purpose != purpose or ch.used_at is not None or ch.expires_at < utcnow()
            or ch.attempts >= sec.CODE_ATTEMPTS):
        raise AuthError("The code has expired, sign in again", code="code_expired")
    user = await session.get(User, ch.user_id)
    if user is None or not user.is_active:
        raise AuthError("User inactive", code="user_inactive")
    return ch, user


@auth_router.post("/login/2fa", response_model=s.LoginOut)
async def login_code(data: s.CodeIn, request: Request, session: AsyncSession = Depends(get_session)):
    ip, ua = sec.client_info(request)
    ch, user = await _challenge(session, data.challenge)
    if not sec.code_ok(ch, data.code):
        ch.attempts += 1
        left = sec.CODE_ATTEMPTS - ch.attempts
        await session.commit()
        await sec.note_attempt((user.email or user.phone or str(user.id)).lower(), user.id, ip, ua, False, "2fa_bad")
        raise AuthError("Wrong code", code="invalid_code", details={"attempts_left": left})
    ch.used_at = utcnow()
    return await _finish_login(session, user, ip, ua, twofa=True)


@auth_router.post("/login/2fa/resend")
async def login_code_resend(data: s.ChallengeIn, session: AsyncSession = Depends(get_session)) -> dict:
    ch, user = await _challenge(session, data.challenge)
    await sec.resend(session, ch, user)
    await session.commit()
    return {"ok": True, "expires_at": ch.expires_at, "hint": sec.tg_hint(user)}


# ------------------------------------------------ forgotten password: a one-time code from the Cora bot
async def _find_login(session: AsyncSession, login_value: str) -> User | None:
    key = login_value.strip().lower()
    return await session.scalar(
        select(User).where(or_(func.lower(User.email) == key, User.phone.in_(_phone_variants(login_value)))))


def _login_key(user: User) -> str:
    return (user.email or user.phone or str(user.id)).lower()[:254]


@auth_router.post("/password/forgot")
async def forgot_password(data: s.ForgotIn, request: Request, session: AsyncSession = Depends(get_session)) -> dict:
    """Send a reset code to the user's Telegram. The answer is the same whether or not the login exists,
    so the form can't be used to find out who works here."""
    ip, ua = sec.client_info(request)
    key = data.login.strip().lower()[:254]
    wait = await sec.reset_rate(session, key, ip)
    if wait:
        raise sec.TooManyAttempts("Too many reset requests, try again later", details={"retry_after": wait})
    user = await _find_login(session, data.login)
    expires = utcnow() + sec.CODE_TTL
    cid = None
    if user is not None and user.is_active and user.tg_id:
        ch = await sec.start_challenge(session, user, ip, ua, purpose="reset")
        cid, expires = ch.id, ch.expires_at
        record(session, actor_id=user.id, action="auth.reset_requested", entity=user,
               meta={"ip": ip, "device": sec.device_name(ua)})
    session.add(LoginAttempt(login=key, user_id=user.id if user else None, ip=ip, user_agent=ua, success=False,
                             reason="reset_sent"))
    await session.commit()
    return {"challenge": cid or secrets.token_urlsafe(32), "via": "telegram", "expires_at": expires.isoformat()}


@auth_router.post("/password/forgot/verify")
async def forgot_verify(data: s.CodeIn, request: Request, session: AsyncSession = Depends(get_session)) -> dict:
    """The code from Telegram is right: hand back a one-time token to set the new password with."""
    ip, ua = sec.client_info(request)
    ch = await session.get(LoginChallenge, data.challenge, with_for_update=True)
    usable = (ch is not None and ch.purpose == "reset" and ch.used_at is None and ch.verified_at is None
              and ch.expires_at > utcnow() and ch.attempts < sec.CODE_ATTEMPTS)
    if not usable:
        # unknown, used or worn out: answer like a wrong code so nothing is learnt from the difference
        raise AuthError("Wrong code", code="invalid_code")
    user = await session.get(User, ch.user_id)
    if not sec.code_ok(ch, data.code) or user is None or not user.is_active:
        ch.attempts += 1
        await session.commit()
        if user is not None:
            await sec.note_attempt(_login_key(user), user.id, ip, ua, False, "reset_bad")
        raise AuthError("Wrong code", code="invalid_code")
    token = sec.new_reset_token(ch)
    await session.commit()
    return {"reset_token": token, "expires_at": ch.expires_at.isoformat(),
            "password_min_length": await get_value(session, "password_min_length"), "name": user.full_name}


@auth_router.post("/password/reset")
async def reset_password(data: s.ResetIn, request: Request, session: AsyncSession = Depends(get_session)) -> dict:
    ip, ua = sec.client_info(request)
    ch = await session.get(LoginChallenge, data.challenge, with_for_update=True)
    if (ch is None or ch.purpose != "reset" or ch.verified_at is None or ch.used_at is not None
            or ch.expires_at < utcnow() or ch.attempts >= sec.CODE_ATTEMPTS):
        raise AuthError("The reset link has expired, start again", code="code_expired")
    if not sec.code_ok(ch, data.reset_token):
        ch.attempts += 1
        await session.commit()
        raise AuthError("The reset link has expired, start again", code="code_expired")
    user = await session.get(User, ch.user_id, with_for_update=True)
    if user is None or not user.is_active:
        raise AuthError("User inactive", code="user_inactive")
    if verify_password(data.new_password, user.password_hash):
        raise BusinessRuleError("The new password is the same as the old one", code="same_password")
    await sec.check_password(session, data.new_password, user)
    now = utcnow()
    user.password_hash = hash_password(data.new_password)
    user.password_changed_at = now
    ch.used_at = now
    # any other code still out there for this user stops working
    await session.execute(LoginChallenge.__table__.update().where(
        LoginChallenge.user_id == user.id, LoginChallenge.used_at.is_(None)).values(used_at=now))
    n = await sec.end_sessions(session, user.id, by=user.id, reason="password_reset")
    session.add(LoginAttempt(login=_login_key(user), user_id=user.id, ip=ip, user_agent=ua, success=True,
                             reason="reset"))  # also lifts a lockout
    record(session, actor_id=user.id, action="auth.password_reset", entity=user,
           meta={"ip": ip, "device": sec.device_name(ua), "sessions_ended": n, "via": "telegram"})
    sec.tg_message(session, user, sec.RESET_DONE_TEXTS, ip=ip or "?", device=sec.device_name(ua))
    await session.commit()
    return {"ok": True}


@auth_router.post("/refresh", response_model=s.TokenPair)
async def refresh(data: s.RefreshIn, request: Request, session: AsyncSession = Depends(get_session)):
    payload = decode_token(data.refresh_token, "refresh")
    stored = await session.get(RefreshToken, payload["jti"], with_for_update=True)
    if stored is None or stored.revoked_at is not None:
        raise AuthError("Refresh token revoked", code="invalid_token")
    user = await session.get(User, stored.user_id)
    if user is None or not user.is_active:
        raise AuthError("User inactive", code="user_inactive")
    sid = stored.session_id
    if sid:
        us = await session.get(UserSession, sid, with_for_update=True)
        if us is None or us.revoked_at is not None:
            raise AuthError("Session ended", code="session_revoked")
        idle = int(await get_value(session, "session_idle_days") or 0)
        if idle and utcnow() - us.last_seen_at > timedelta(days=idle):
            await sec.end_sessions(session, user.id, by=None, reason="idle", only=sid)
            await session.commit()
            raise AuthError("Session expired", code="session_revoked")
        us.last_seen_at = utcnow()
    else:  # a token from before device sessions: give it one
        ip, ua = sec.client_info(request)
        us = sec.new_session(session, user, ip, ua, False)
        await session.flush()
        sid = us.id
    stored.revoked_at = utcnow()  # rotation: each refresh token works once
    tokens = await _issue_tokens(session, user, sid)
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
        if stored.session_id:
            await sec.end_sessions(session, stored.user_id, by=stored.user_id, reason="logout", only=stored.session_id)
        await session.commit()


@auth_router.get("/me", response_model=s.MeOut)
async def me(principal: Principal = Depends(get_principal), session: AsyncSession = Depends(get_session)):
    perms = (
        {code: ["all"] for code in PERMISSIONS}
        if principal.user.is_superadmin
        else principal.permissions()
    )
    warning = "link_telegram" if await sec.policy_blocked(session, principal.user) else None
    return s.MeOut(user=s.UserOut.model_validate(principal.user), permissions=perms, session_id=principal.sid,
                   security_warning=warning)


# ------------------------------------------- linking one's own Telegram to the Cora bot (for login codes)
@auth_router.post("/telegram/link")
async def telegram_link(request: Request, principal: Principal = Depends(get_principal),
                        session: AsyncSession = Depends(get_session)) -> dict:
    """A one-time t.me link: opening it in Telegram and pressing Start ties that Telegram to this account.
    An account that already has a Telegram can't move it by itself (an admin unlinks it first),
    so a stolen session can't redirect the login codes."""
    user = await session.get(User, principal.id, with_for_update=True)
    if user.tg_id:
        raise Conflict("Telegram is already linked", code="telegram_linked")
    ip, ua = sec.client_info(request)
    token, expires = await sec.start_link(session, user, ip, ua)
    record(session, actor_id=user.id, action="auth.telegram_link_started", entity=user,
           meta={"ip": ip, "device": sec.device_name(ua)})
    await session.commit()
    bot = get_settings().bot_username.lstrip("@")
    return {"url": f"https://t.me/{bot}?start=link_{token}", "bot": bot, "expires_at": expires.isoformat()}


@auth_router.get("/telegram/link/status")
async def telegram_link_status(principal: Principal = Depends(get_principal)) -> dict:
    return {"linked": bool(principal.user.tg_id), "hint": sec.tg_hint(principal.user)}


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
    await sec.check_password(session, data.password, User(full_name=data.full_name, email=data.email, phone=data.phone))
    user = User(
        full_name=data.full_name,
        email=data.email,
        phone=data.phone,
        password_hash=hash_password(data.password),
        password_changed_at=utcnow(),
        team_id=data.team_id,
        region=data.region,
        tg_id=data.tg_id,
        language=data.language,
    )
    session.add(user)
    await session.flush()
    role_ids = await _set_roles(session, user.id, data.role_ids)
    from app.modules.chats.welcome import welcome_new_employee

    await welcome_new_employee(session, user, role_ids)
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
    tg_changed = "tg_id" in changes and changes["tg_id"] != user.tg_id
    if tg_changed and changes["tg_id"] and await session.scalar(
            select(User.id).where(User.tg_id == changes["tg_id"], User.id != user.id)):
        raise Conflict("This Telegram belongs to another account", code="telegram_taken")
    for key, value in changes.items():
        setattr(user, key, value)
    if tg_changed and user.id != principal.id:
        # the login codes now go elsewhere: whoever was signed in signs in again with the new Telegram
        await sec.end_sessions(session, user.id, by=principal.id, reason="telegram_changed")
        await sec.alert_superadmins(
            session, type="security.telegram_changed", exclude=principal.id, entity_id=user.id,
            title="Telegram сотрудника изменён",
            body=f"{principal.user.full_name} → {user.full_name}: Telegram {'отвязан' if not user.tg_id else 'изменён'}",
            params={"actor": principal.user.full_name, "name": user.full_name})
    if password:
        await sec.check_password(session, password, user)
        user.password_hash = hash_password(password)
        user.password_changed_at = utcnow()
        # a reset password logs the person out everywhere
        await sec.end_sessions(session, user.id, by=principal.id, reason="password_reset")
    if changes.get("is_active") is False:
        await _revoke_all(session, user.id)
        await sec.end_sessions(session, user.id, by=principal.id, reason="deactivated")
    record(session, actor_id=principal.id, action="user.update", entity=user, before=before, after=snapshot(user))
    if password:
        record(session, actor_id=principal.id, action="user.password_reset", entity=user)
        if user.id != principal.id:
            sec.tg_message(session, user, sec.PASSWORD_CHANGED_TEXTS, ip="admin", device=principal.user.full_name)
            await sec.alert_superadmins(
                session, type="security.password_reset", exclude=principal.id, entity_id=user.id,
                title="Пароль сотрудника сброшен", body=f"{principal.user.full_name} → {user.full_name}",
                params={"actor": principal.user.full_name, "name": user.full_name})
    await session.commit()
    return s.UserDetail(**s.UserOut.model_validate(user).model_dump(), role_ids=await _role_ids(session, user.id))


async def _holdings(session: AsyncSession, user_id: int) -> dict[str, int]:
    """What a person is responsible for: it has to go to someone before they are deleted."""
    from app.modules.crm.models import Lead, Task
    from app.modules.customers.models import Customer
    from app.modules.support.models import SupportTicket

    async def count(model, *where) -> int:
        return await session.scalar(select(func.count()).select_from(model).where(*where)) or 0

    return {
        "leads": await count(Lead, Lead.responsible_id == user_id),
        "tasks": await count(Task, Task.responsible_id == user_id),
        "customers": await count(Customer, or_(Customer.attached_user_id == user_id,
                                               Customer.installed_by_id == user_id)),
        "tickets": await count(SupportTicket, SupportTicket.responsible_id == user_id),
    }


async def _check_deletable(session: AsyncSession, principal: Principal, user: User) -> None:
    if user.id == principal.id:
        raise BusinessRuleError("You cannot delete yourself", code="self_delete")
    if user.is_superadmin:
        if not principal.user.is_superadmin:
            raise PermissionDenied("Only a superadmin can delete a superadmin")
        others = await session.scalar(select(func.count()).select_from(User).where(
            User.is_superadmin.is_(True), User.is_active.is_(True), User.id != user.id))
        if not others:
            raise BusinessRuleError("The last superadmin cannot be deleted", code="last_superadmin")


@users_router.get("/{user_id}/holdings")
async def user_holdings(
    user_id: int,
    principal: Principal = Depends(require("users.manage")),
    session: AsyncSession = Depends(get_session),
) -> dict[str, int]:
    user = await _get_user(session, user_id)
    return await _holdings(session, user.id)


@users_router.delete("/{user_id}", status_code=204)
async def delete_user(
    user_id: int,
    reassign_to: int | None = Query(None, description="Lidlar, vazifalar, mijozlar va murojaatlar shu xodimga o'tadi"),
    principal: Principal = Depends(require("users.manage")),
    session: AsyncSession = Depends(get_session),
):
    """Deletes the person for good. Their work goes to `reassign_to`; history keeps the records, without the name."""
    from sqlalchemy import update

    from app.modules.crm.models import Lead, Task
    from app.modules.customers.models import Customer
    from app.modules.support.models import SupportTicket

    user = await _get_user(session, user_id)
    await _check_deletable(session, principal, user)
    held = await _holdings(session, user.id)
    heir = None
    if reassign_to is not None:
        if reassign_to == user.id:
            raise BusinessRuleError("Choose someone else", code="reassign_self")
        heir = await session.get(User, reassign_to)
        if heir is None or not heir.is_active:
            raise BusinessRuleError("Choose an active employee", code="reassign_invalid")
    elif held["leads"] or held["tasks"]:
        raise BusinessRuleError("Leads and tasks need a new responsible", code="reassign_required", details=held)

    to = heir.id if heir else None
    if to is not None:
        await session.execute(update(Lead).where(Lead.responsible_id == user.id).values(responsible_id=to))
        await session.execute(update(Task).where(Task.responsible_id == user.id).values(responsible_id=to))
    await session.execute(update(Customer).where(Customer.attached_user_id == user.id).values(attached_user_id=to))
    await session.execute(update(Customer).where(Customer.installed_by_id == user.id).values(installed_by_id=to))
    await session.execute(
        update(SupportTicket).where(SupportTicket.responsible_id == user.id).values(responsible_id=to))

    before = {**snapshot(user), "role_ids": await _role_ids(session, user.id)}
    name = user.full_name
    record(session, actor_id=principal.id, action="user.delete", entity=user, before=before,
           meta={"reassign_to": to, "moved": held})
    await sec.alert_superadmins(
        session, type="security.user_deleted", exclude=principal.id, entity_id=None,
        title="Сотрудник удалён", body=f"{principal.user.full_name} → {name}",
        params={"actor": principal.user.full_name, "name": name})
    await session.flush()
    session.expunge(user)
    await session.execute(delete(User).where(User.id == user_id))
    await session.commit()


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
    if not principal.user.is_superadmin:
        if user.id == principal.id:
            raise PermissionDenied("You cannot change your own roles", code="self_roles")
        if user.is_superadmin:
            raise PermissionDenied("Only a superadmin can edit a superadmin")
    before = await _role_ids(session, user.id)
    after = await _set_roles(session, user.id, data.role_ids)
    if before != after:
        await sec.alert_superadmins(
            session, type="security.roles_changed", exclude=principal.id, entity_id=user.id,
            title="Роли сотрудника изменены", body=f"{principal.user.full_name} → {user.full_name}",
            params={"actor": principal.user.full_name, "name": user.full_name})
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
    if not principal.user.is_superadmin and await session.scalar(
            select(UserRole.role_id).where(UserRole.role_id == role.id, UserRole.user_id == principal.id)):
        raise PermissionDenied("You cannot change the rights of your own role", code="own_role")
    before = (await _role_out(session, role)).permissions
    after = await _replace_grants(session, role.id, grants)
    await sec.alert_superadmins(
        session, type="security.role_rights", exclude=principal.id, entity_type="role", entity_id=role.id,
        title="Права роли изменены", body=f"{principal.user.full_name} → {role.name}",
        params={"actor": principal.user.full_name, "name": role.name})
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
    if not principal.user.is_superadmin and await session.scalar(
            select(UserRole.role_id).where(UserRole.role_id == role.id, UserRole.user_id == principal.id)):
        raise PermissionDenied("You cannot delete your own role", code="own_role")
    record(session, actor_id=principal.id, action="role.delete", entity=role, before=snapshot(role))
    await sec.alert_superadmins(
        session, type="security.role_rights", exclude=principal.id, entity_type="role", entity_id=role.id,
        title="Роль удалена", body=f"{principal.user.full_name} → {role.name}",
        params={"actor": principal.user.full_name, "name": role.name})
    await session.delete(role)
    await session.commit()
