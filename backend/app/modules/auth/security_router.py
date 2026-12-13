"""My security (devices, password, Telegram code) and the admins' security overview."""

from datetime import timedelta

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db import get_session, utcnow
from app.core.deps import Principal, get_principal, require
from app.core.errors import AuthError, BusinessRuleError, NotFound, PermissionDenied
from app.core.security import hash_password, verify_password
from app.modules.audit.service import record
from app.modules.auth import schemas as s
from app.modules.auth import security as sec
from app.modules.auth.models import LoginAttempt, User, UserSession
from app.modules.settings.service import get_value

router = APIRouter(tags=["security"])


def _session_out(us: UserSession, current: str | None, user: User | None = None) -> dict:
    out = {"id": us.id, "device": sec.device_name(us.user_agent), "user_agent": us.user_agent, "ip": us.ip,
           "created_at": us.created_at, "last_seen_at": us.last_seen_at, "twofa": us.twofa, "current": us.id == current,
           "revoked_at": us.revoked_at, "revoke_reason": us.revoke_reason}
    if user is not None:
        out["user"] = {"id": user.id, "full_name": user.full_name, "is_superadmin": user.is_superadmin}
    return out


def _attempt_out(a: LoginAttempt) -> dict:
    return {"id": a.id, "login": a.login, "user_id": a.user_id, "ip": a.ip, "device": sec.device_name(a.user_agent),
            "success": a.success, "reason": a.reason, "created_at": a.created_at}


# ------------------------------------------------------------------ me
@router.get("/auth/security")
async def my_security(principal: Principal = Depends(get_principal), session: AsyncSession = Depends(get_session)) -> dict:
    user = principal.user
    sessions = (await session.scalars(select(UserSession).where(
        UserSession.user_id == user.id, UserSession.revoked_at.is_(None)).order_by(UserSession.last_seen_at.desc()))).all()
    attempts = (await session.scalars(select(LoginAttempt).where(LoginAttempt.user_id == user.id)
                                      .order_by(LoginAttempt.created_at.desc()).limit(15))).all()
    return {
        "twofa_enabled": user.twofa_enabled,
        "twofa_policy": await get_value(session, "twofa_mode"),
        "twofa_active": await sec.needs_code(session, user),
        "twofa_forced": (await get_value(session, "twofa_mode")) == "all"
        or ((await get_value(session, "twofa_mode")) == "admins" and await sec.is_admin(session, user)),
        "tg_linked": bool(user.tg_id),
        "password_changed_at": user.password_changed_at,
        "password_min_length": await get_value(session, "password_min_length"),
        "sessions": [_session_out(us, principal.sid) for us in sessions],
        "attempts": [_attempt_out(a) for a in attempts],
    }


@router.delete("/auth/sessions/{sid}", status_code=204)
async def end_my_session(sid: str, principal: Principal = Depends(get_principal),
                         session: AsyncSession = Depends(get_session)):
    n = await sec.end_sessions(session, principal.id, by=principal.id, reason="ended", only=sid)
    if not n:
        raise NotFound("Session not found")
    record(session, actor_id=principal.id, action="auth.session_end", entity_type="user", entity_id=principal.id,
           meta={"session": sid[:8]})
    await session.commit()


@router.post("/auth/sessions/end-others")
async def end_other_sessions(principal: Principal = Depends(get_principal),
                             session: AsyncSession = Depends(get_session)) -> dict:
    n = await sec.end_sessions(session, principal.id, by=principal.id, reason="ended", keep=principal.sid)
    record(session, actor_id=principal.id, action="auth.session_end", entity_type="user", entity_id=principal.id,
           meta={"others": n})
    await session.commit()
    return {"ended": n}


@router.post("/auth/password")
async def change_password(data: s.PasswordChange, request: Request, principal: Principal = Depends(get_principal),
                          session: AsyncSession = Depends(get_session)) -> dict:
    user = await session.get(User, principal.id, with_for_update=True)
    if not verify_password(data.current_password, user.password_hash):
        raise AuthError("Current password is wrong", code="wrong_password")
    if verify_password(data.new_password, user.password_hash):
        raise BusinessRuleError("The new password is the same as the old one", code="same_password")
    await sec.check_password(session, data.new_password, user)
    user.password_hash = hash_password(data.new_password)
    user.password_changed_at = utcnow()
    n = await sec.end_sessions(session, user.id, by=user.id, reason="password_change", keep=principal.sid)
    record(session, actor_id=user.id, action="auth.password_change", entity=user, meta={"sessions_ended": n})
    ip, ua = sec.client_info(request)
    sec.tg_message(session, user, sec.PASSWORD_CHANGED_TEXTS, ip=ip or "?", device=sec.device_name(ua))
    await session.commit()
    return {"ok": True, "sessions_ended": n}


@router.put("/auth/2fa")
async def toggle_2fa(data: s.TwoFAToggle, principal: Principal = Depends(get_principal),
                     session: AsyncSession = Depends(get_session)) -> dict:
    user = await session.get(User, principal.id, with_for_update=True)
    if not verify_password(data.password, user.password_hash):
        raise AuthError("Password is wrong", code="wrong_password")
    if data.enabled and not user.tg_id:
        raise BusinessRuleError("Link your Telegram first", code="telegram_required")
    if not data.enabled:
        mode = await get_value(session, "twofa_mode")
        if mode == "all" or (mode == "admins" and await sec.is_admin(session, user)):
            raise BusinessRuleError("The company policy requires the code for you", code="policy_requires")
    user.twofa_enabled = data.enabled
    record(session, actor_id=user.id, action="auth.2fa_on" if data.enabled else "auth.2fa_off", entity=user)
    if not data.enabled and (user.is_superadmin or await sec.is_admin(session, user)):
        await sec.alert_superadmins(session, type="security.2fa_off", exclude=user.id, entity_id=user.id,
                                    title="Админ отключил код входа", body=user.full_name,
                                    params={"name": user.full_name})
    await session.commit()
    return {"ok": True, "twofa_enabled": user.twofa_enabled}


# ------------------------------------------------------------------ admins
class UnlockIn(BaseModel):
    login: str = Field(min_length=1, max_length=254)


@router.get("/security/overview")
async def overview(_: Principal = Depends(require("users.manage")), session: AsyncSession = Depends(get_session)) -> dict:
    now = utcnow()
    day = now - timedelta(hours=24)
    minutes = int(await get_value(session, "lockout_minutes") or 15)
    limit = int(await get_value(session, "lockout_attempts") or 5)
    rows = (await session.execute(select(UserSession, User).join(User, User.id == UserSession.user_id)
                                  .where(UserSession.revoked_at.is_(None))
                                  .order_by(UserSession.last_seen_at.desc()).limit(200))).all()
    attempts = (await session.scalars(select(LoginAttempt).order_by(LoginAttempt.created_at.desc()).limit(60))).all()
    failed_24h = await session.scalar(select(func.count()).select_from(LoginAttempt).where(
        LoginAttempt.success.is_(False), LoginAttempt.reason.in_(("bad_password", "2fa_bad", "locked")),
        LoginAttempt.created_at > day)) or 0
    ok_24h = await session.scalar(select(func.count()).select_from(LoginAttempt).where(
        LoginAttempt.success.is_(True), LoginAttempt.reason == "ok", LoginAttempt.created_at > day)) or 0
    logins = set(await session.scalars(select(LoginAttempt.login).where(
        LoginAttempt.success.is_(False), LoginAttempt.created_at > now - timedelta(minutes=minutes))))
    locked = []
    for lg in sorted(logins):
        wait = await sec.lock_state(session, lg, None)
        if wait:
            locked.append({"login": lg, "retry_after": wait})
    users = (await session.scalars(select(User).where(User.is_active.is_(True)))).all()
    policy = await get_value(session, "twofa_mode")
    protected, exposed = 0, []
    for u in users:
        if await sec.needs_code(session, u):
            protected += 1
        elif await sec.is_admin(session, u):
            exposed.append({"id": u.id, "full_name": u.full_name, "tg_linked": bool(u.tg_id)})
    return {
        "policy": {"twofa_mode": policy, "lockout_attempts": limit, "lockout_minutes": minutes,
                   "password_min_length": await get_value(session, "password_min_length"),
                   "session_idle_days": await get_value(session, "session_idle_days"),
                   "google_client_id": await get_value(session, "google_client_id") or ""},
        "stats": {"active_sessions": len(rows), "failed_24h": failed_24h, "logins_24h": ok_24h,
                  "locked": len(locked), "users": len(users), "twofa_users": protected},
        "sessions": [_session_out(us, None, u) for us, u in rows],
        "attempts": [_attempt_out(a) for a in attempts],
        "locked": locked,
        "admins_without_2fa": exposed,
    }


@router.delete("/security/sessions/{sid}", status_code=204)
async def end_any_session(sid: str, principal: Principal = Depends(require("users.manage")),
                          session: AsyncSession = Depends(get_session)):
    us = await session.get(UserSession, sid)
    if us is None or us.revoked_at is not None:
        raise NotFound("Session not found")
    owner = await session.get(User, us.user_id)
    if owner.is_superadmin and not principal.user.is_superadmin:
        raise PermissionDenied("Only a superadmin can end a superadmin's session")
    await sec.end_sessions(session, us.user_id, by=principal.id, reason="admin", only=sid)
    record(session, actor_id=principal.id, action="security.session_end", entity=owner, meta={"session": sid[:8]})
    await session.commit()


@router.post("/security/users/{user_id}/end-sessions")
async def end_user_sessions(user_id: int, principal: Principal = Depends(require("users.manage")),
                            session: AsyncSession = Depends(get_session)) -> dict:
    owner = await session.get(User, user_id)
    if owner is None:
        raise NotFound("User not found")
    if owner.is_superadmin and not principal.user.is_superadmin:
        raise PermissionDenied("Only a superadmin can end a superadmin's sessions")
    keep = principal.sid if owner.id == principal.id else None
    n = await sec.end_sessions(session, owner.id, by=principal.id, reason="admin", keep=keep)
    record(session, actor_id=principal.id, action="security.session_end", entity=owner, meta={"ended": n})
    await session.commit()
    return {"ended": n}


@router.post("/security/unlock")
async def unlock(data: UnlockIn, principal: Principal = Depends(require("users.manage")),
                 session: AsyncSession = Depends(get_session)) -> dict:
    session.add(LoginAttempt(login=data.login.strip().lower()[:254], success=True, reason="unlock"))
    record(session, actor_id=principal.id, action="security.unlock", entity_type="login", entity_id=data.login[:64])
    await session.commit()
    return {"ok": True}
