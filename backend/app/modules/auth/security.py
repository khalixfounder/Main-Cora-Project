"""Sign-in security: lockouts, Telegram login codes, device sessions, password rules, new-device alerts."""

import hashlib
import hmac
import re
import secrets
import uuid
from datetime import datetime, timedelta

from fastapi import Request
from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.db import SessionLocal, utcnow
from app.core.errors import AppError, BusinessRuleError
from app.modules.auth.models import LoginAttempt, LoginChallenge, RefreshToken, User, UserRole, Role, UserSession
from app.modules.settings.service import get_value

CODE_TTL = timedelta(minutes=5)
CODE_ATTEMPTS = 5
RESEND_AFTER = timedelta(seconds=30)
IP_FAILS = 30  # failed tries from one address in the lockout window before it is blocked
RESET_PER_LOGIN = 3  # reset codes for one login per lockout window
RESET_PER_IP = 10  # reset codes asked from one address per lockout window
RESET_TTL = timedelta(minutes=10)  # time to type the new password after the code is accepted
ADMIN_ROLES = {"admin"}
ADMIN_PERMS = ("users.manage", "roles.manage", "settings.manage")


class TooManyAttempts(AppError):
    status_code = 429
    code = "too_many_attempts"


def client_info(request: Request) -> tuple[str | None, str | None]:
    """The caller's address (as our own proxy saw it; a forged X-Forwarded-For is ignored) and browser."""
    from app.core.middleware import client_ip

    ip = client_ip(request.headers.get("x-forwarded-for"), request.client.host if request.client else None)
    return (ip[:64] if ip else None), (request.headers.get("user-agent") or "")[:300] or None


# ------------------------------------------------------------------ passwords
async def check_password(session: AsyncSession, password: str, user: User | None = None) -> None:
    """At least N characters, letters and digits, not the user's own email/phone/name."""
    min_len = int(await get_value(session, "password_min_length") or 10)
    problems = []
    if len(password) < min_len:
        problems.append("length")
    if not re.search(r"[A-Za-zА-Яа-яЁёҒғҚқҲҳҶҷӢӣӮӯ]", password) or not re.search(r"\d", password):
        problems.append("letters_digits")
    low = password.lower()
    if user is not None:
        for v in (user.email, user.phone, user.full_name):
            if v and len(v) >= 4 and (v.lower() in low or low in v.lower()):
                problems.append("personal")
                break
    if low in {"password1", "qwerty123", "1234567890", "parol12345", "admin12345"}:
        problems.append("common")
    if problems:
        raise BusinessRuleError("The password is too weak", code="weak_password",
                                details={"problems": problems, "min_length": min_len})


# ------------------------------------------------------------------ lockouts
async def lock_state(session: AsyncSession, login: str, ip: str | None) -> int:
    """Seconds until this login (or address) may try again; 0 when free."""
    attempts = int(await get_value(session, "lockout_attempts") or 5)
    window = timedelta(minutes=int(await get_value(session, "lockout_minutes") or 15))
    now = utcnow()
    since = now - window
    # failures after the last success or admin unlock
    reset = await session.scalar(select(func.max(LoginAttempt.created_at))
                                 .where(LoginAttempt.login == login, LoginAttempt.success.is_(True)))
    start = max(since, reset) if reset else since
    rows = (await session.scalars(
        select(LoginAttempt.created_at).where(LoginAttempt.login == login, LoginAttempt.success.is_(False),
                                              LoginAttempt.reason.in_(("bad_password", "2fa_bad", "reset_bad")),
                                              LoginAttempt.created_at > start)
        .order_by(LoginAttempt.created_at.desc()).limit(attempts))).all()
    if attempts and len(rows) >= attempts:
        return max(1, int((rows[-1] + window - now).total_seconds()))
    if ip:
        n = await session.scalar(select(func.count()).select_from(LoginAttempt).where(
            LoginAttempt.ip == ip, LoginAttempt.success.is_(False), LoginAttempt.reason == "bad_password",
            LoginAttempt.created_at > since))
        if (n or 0) >= IP_FAILS:
            return int(window.total_seconds())
    return 0


async def note_attempt(login: str, user_id: int | None, ip: str | None, ua: str | None, success: bool, reason: str) -> None:
    """Written in its own transaction: a failed login rolls the request back but must still count."""
    async with SessionLocal() as s:
        s.add(LoginAttempt(login=login[:254], user_id=user_id, ip=ip, user_agent=ua, success=success, reason=reason))
        await s.commit()


# ------------------------------------------------------------------ 2FA
async def is_admin(session: AsyncSession, user: User) -> bool:
    if user.is_superadmin:
        return True
    from app.core.deps import load_grants

    grants = await load_grants(session, user.id)
    if any(p in grants for p in ADMIN_PERMS):
        return True
    codes = set(await session.scalars(select(Role.code).join(UserRole, UserRole.role_id == Role.id)
                                      .where(UserRole.user_id == user.id)))
    return bool(codes & ADMIN_ROLES)


async def needs_code(session: AsyncSession, user: User) -> bool:
    """The policy (off | admins | all) or the user's own choice asks for a code, and we can deliver it."""
    if not user.tg_id:
        return False
    if user.twofa_enabled:
        return True
    mode = await get_value(session, "twofa_mode")
    return mode == "all" or (mode == "admins" and await is_admin(session, user))


async def policy_blocked(session: AsyncSession, user: User) -> bool:
    """The policy wants a code but there is no Telegram to send it to: the user must link one first."""
    if user.tg_id:
        return False
    mode = await get_value(session, "twofa_mode")
    return mode == "all" or (mode == "admins" and await is_admin(session, user))


def _hash_code(challenge_id: str, code: str) -> str:
    key = hashlib.sha256(("cora-2fa|" + get_settings().jwt_secret).encode()).digest()
    return hmac.new(key, f"{challenge_id}:{code}".encode(), hashlib.sha256).hexdigest()


def tg_message(session: AsyncSession, user: User, texts: dict[str, str], **values) -> None:
    """A private Telegram message from the Cora bot to a staff member (if their Telegram is linked)."""
    if not user.tg_id:
        return
    from app.modules.integrations.outbound import queue

    lang = user.language if user.language in texts else "ru"
    queue(session, "staff", "staff_dm", {"tg_id": user.tg_id, "text": texts[lang].format(**values)}, user.id)


def _send_code(session: AsyncSession, user: User, code: str, ip: str | None, purpose: str = "login") -> None:
    tg_message(session, user, RESET_TEXTS if purpose == "reset" else TEXTS, code=code, ip=ip or "?")


TEXTS = {
    "uz": "🔐 Cora'ga kirish kodi: {code}\n5 daqiqa amal qiladi. Siz kirmayotgan bo'lsangiz, hech kimga bermang (IP: {ip}).",
    "tg": "🔐 Рамзи воридшавӣ ба Cora: {code}\n5 дақиқа эътибор дорад. Агар шумо ворид нашавед, ба касе надиҳед (IP: {ip}).",
    "ru": "🔐 Код входа в Cora: {code}\nДействует 5 минут. Если входите не вы — никому не сообщайте (IP: {ip}).",
    "en": "🔐 Cora sign-in code: {code}\nValid for 5 minutes. If this isn't you, don't share it (IP: {ip}).",
}


RESET_TEXTS = {
    "uz": "🔑 Cora parolini tiklash kodi: {code}\n5 daqiqa amal qiladi. Siz so'ramagan bo'lsangiz, kodni hech kimga bermang — parolingiz o'zgarmaydi (IP: {ip}).",
    "tg": "🔑 Рамзи барқарор кардани пароли Cora: {code}\n5 дақиқа эътибор дорад. Агар шумо дархост накарда бошед, ба касе надиҳед — парол тағйир намеёбад (IP: {ip}).",
    "ru": "🔑 Код восстановления пароля Cora: {code}\nДействует 5 минут. Если вы не запрашивали — никому не сообщайте, пароль не изменится (IP: {ip}).",
    "en": "🔑 Cora password reset code: {code}\nValid for 5 minutes. If you didn't ask for it, don't share it — your password stays the same (IP: {ip}).",
}

RESET_DONE_TEXTS = {
    "uz": "✅ Cora parolingiz Telegram kodi orqali yangilandi. Barcha qurilmalardan chiqarildingiz.\nBu siz bo'lmasangiz, darhol admin bilan bog'laning (IP: {ip}, {device}).",
    "tg": "✅ Пароли Cora бо рамзи Telegram нав шуд. Аз ҳамаи дастгоҳҳо баромадед.\nАгар ин шумо набошед, фавран ба админ муроҷиат кунед (IP: {ip}, {device}).",
    "ru": "✅ Пароль Cora изменён по коду из Telegram. Все устройства вышли из аккаунта.\nЕсли это были не вы — срочно свяжитесь с админом (IP: {ip}, {device}).",
    "en": "✅ Your Cora password was reset with a Telegram code. All devices were signed out.\nIf this wasn't you, contact an admin right away (IP: {ip}, {device}).",
}

NEW_DEVICE_TEXTS = {
    "uz": "⚠️ Cora'ga yangi qurilmadan kirildi: {device} (IP: {ip}).\nBu siz bo'lmasangiz: Xavfsizlik bo'limida sessiyani tugating va parolni almashtiring.",
    "tg": "⚠️ Ба Cora аз дастгоҳи нав ворид шуданд: {device} (IP: {ip}).\nАгар ин шумо набошед: дар бахши Амният сессияро қатъ кунед ва паролро иваз кунед.",
    "ru": "⚠️ Вход в Cora с нового устройства: {device} (IP: {ip}).\nЕсли это не вы: завершите сеанс в разделе «Безопасность» и смените пароль.",
    "en": "⚠️ New device signed in to Cora: {device} (IP: {ip}).\nIf this wasn't you: end the session under Security and change your password.",
}

PASSWORD_CHANGED_TEXTS = {
    "uz": "🔒 Cora parolingiz o'zgartirildi ({device}, IP: {ip}). Bu siz bo'lmasangiz, darhol admin bilan bog'laning.",
    "tg": "🔒 Пароли Cora иваз шуд ({device}, IP: {ip}). Агар ин шумо набошед, фавран ба админ муроҷиат кунед.",
    "ru": "🔒 Пароль Cora изменён ({device}, IP: {ip}). Если это были не вы — срочно свяжитесь с админом.",
    "en": "🔒 Your Cora password was changed ({device}, IP: {ip}). If this wasn't you, contact an admin right away.",
}


async def start_challenge(session: AsyncSession, user: User, ip: str | None, ua: str | None,
                          purpose: str = "login") -> LoginChallenge:
    cid = secrets.token_urlsafe(32)
    code = f"{secrets.randbelow(1_000_000):06d}"
    ch = LoginChallenge(id=cid, user_id=user.id, code_hash=_hash_code(cid, code), expires_at=utcnow() + CODE_TTL,
                        ip=ip, user_agent=ua, purpose=purpose)
    session.add(ch)
    _send_code(session, user, code, ip, purpose)
    return ch


async def reset_rate(session: AsyncSession, login: str, ip: str | None) -> int:
    """Seconds to wait before another reset code may be sent for this login or from this address; 0 when free."""
    window = timedelta(minutes=int(await get_value(session, "lockout_minutes") or 15))
    now = utcnow()
    rows = (await session.scalars(select(LoginAttempt.created_at).where(
        LoginAttempt.login == login, LoginAttempt.reason == "reset_sent", LoginAttempt.created_at > now - window)
        .order_by(LoginAttempt.created_at.desc()).limit(RESET_PER_LOGIN))).all()
    if len(rows) >= RESET_PER_LOGIN:
        return max(1, int((rows[-1] + window - now).total_seconds()))
    if ip:
        n = await session.scalar(select(func.count()).select_from(LoginAttempt).where(
            LoginAttempt.ip == ip, LoginAttempt.reason == "reset_sent", LoginAttempt.created_at > now - window))
        if (n or 0) >= RESET_PER_IP:
            return int(window.total_seconds())
    return 0


def new_reset_token(ch: LoginChallenge) -> str:
    """After the code is accepted: a fresh one-time secret, valid a few minutes, to set the new password with."""
    token = secrets.token_urlsafe(32)
    ch.code_hash, ch.verified_at, ch.expires_at, ch.attempts = _hash_code(ch.id, token), utcnow(), utcnow() + RESET_TTL, 0
    return token


async def resend(session: AsyncSession, ch: LoginChallenge, user: User) -> LoginChallenge:
    if utcnow() - ch.sent_at < RESEND_AFTER:
        raise TooManyAttempts("Wait before asking for a new code", details={"retry_after": 30})
    code = f"{secrets.randbelow(1_000_000):06d}"
    ch.code_hash, ch.sent_at, ch.expires_at, ch.attempts = _hash_code(ch.id, code), utcnow(), utcnow() + CODE_TTL, 0
    _send_code(session, user, code, ch.ip, ch.purpose)
    return ch


def code_ok(ch: LoginChallenge, code: str) -> bool:
    return hmac.compare_digest(ch.code_hash, _hash_code(ch.id, code.strip()))


def tg_hint(user: User) -> str:
    return f"Telegram ···{str(user.tg_id)[-3:]}" if user.tg_id else ""


# ------------------------------------------------------------------ sessions
def new_session(session: AsyncSession, user: User, ip: str | None, ua: str | None, twofa: bool) -> UserSession:
    us = UserSession(id=uuid.uuid4().hex, user_id=user.id, ip=ip, user_agent=ua, twofa=twofa)
    session.add(us)
    return us


async def end_sessions(session: AsyncSession, user_id: int, *, by: int | None, reason: str,
                       keep: str | None = None, only: str | None = None) -> int:
    """End device sessions (all, all but `keep`, or just `only`) and their refresh tokens."""
    now = utcnow()
    cond = [UserSession.user_id == user_id, UserSession.revoked_at.is_(None)]
    if keep:
        cond.append(UserSession.id != keep)
    if only:
        cond.append(UserSession.id == only)
    ids = list(await session.scalars(select(UserSession.id).where(*cond)))
    if ids:
        await session.execute(update(UserSession).where(UserSession.id.in_(ids))
                              .values(revoked_at=now, revoked_by_id=by, revoke_reason=reason))
    tcond = [RefreshToken.user_id == user_id, RefreshToken.revoked_at.is_(None)]
    if only:
        tcond.append(RefreshToken.session_id == only)
    elif keep:
        tcond.append((RefreshToken.session_id != keep) | RefreshToken.session_id.is_(None))
    await session.execute(update(RefreshToken).where(*tcond).values(revoked_at=now))
    return len(ids)


async def is_new_device(session: AsyncSession, user_id: int, ip: str | None, ua: str | None) -> bool:
    """No earlier successful sign-in from this browser and address in 90 days (and not the very first one)."""
    since = utcnow() - timedelta(days=90)
    any_before = await session.scalar(select(func.count()).select_from(LoginAttempt).where(
        LoginAttempt.user_id == user_id, LoginAttempt.success.is_(True), LoginAttempt.reason == "ok"))
    if not any_before:
        return False
    same = await session.scalar(select(func.count()).select_from(LoginAttempt).where(
        LoginAttempt.user_id == user_id, LoginAttempt.success.is_(True), LoginAttempt.reason == "ok",
        LoginAttempt.ip == ip, LoginAttempt.user_agent == ua, LoginAttempt.created_at > since))
    return not same


def device_name(ua: str | None) -> str:
    """'Chrome · macOS' from a user agent, good enough for a list."""
    ua = ua or ""
    browser = next((b for k, b in (("Edg/", "Edge"), ("OPR/", "Opera"), ("YaBrowser", "Yandex"), ("Firefox/", "Firefox"),
                                   ("Chrome/", "Chrome"), ("Safari/", "Safari")) if k in ua), "Browser")
    osn = next((o for k, o in (("iPhone", "iPhone"), ("iPad", "iPad"), ("Android", "Android"), ("Windows", "Windows"),
                               ("Mac OS X", "macOS"), ("Linux", "Linux")) if k in ua), "")
    return f"{browser} · {osn}" if osn else browser


# ------------------------------------------------------------------ linking a staff member's Telegram
LINK_TTL = timedelta(minutes=15)

LINKED_TEXTS = {
    "uz": "✅ Telegram Cora hisobingizga ulandi ({name}). Endi kirishda bir martalik kod shu yerga keladi.",
    "tg": "✅ Telegram ба ҳисоби Cora пайваст шуд ({name}). Акнун рамзи яккаратаи воридшавӣ ба ин ҷо меояд.",
    "ru": "✅ Telegram привязан к вашему аккаунту Cora ({name}). Теперь одноразовый код для входа будет приходить сюда.",
    "en": "✅ Telegram is now linked to your Cora account ({name}). Your one-time sign-in codes will arrive here.",
}


def link_key(token: str) -> str:
    """Only a hash of the link token is stored: a leaked table row can't be used to link someone else's Telegram."""
    return hashlib.sha256(("cora-tglink|" + token).encode()).hexdigest()


async def start_link(session: AsyncSession, user: User, ip: str | None, ua: str | None) -> tuple[str, datetime]:
    """A fresh one-time token for t.me/<bot>?start=link_<token>; earlier unused ones stop working."""
    now = utcnow()
    await session.execute(LoginChallenge.__table__.update().where(
        LoginChallenge.user_id == user.id, LoginChallenge.purpose == "tglink",
        LoginChallenge.used_at.is_(None)).values(used_at=now))
    token = secrets.token_urlsafe(24)
    ch = LoginChallenge(id=link_key(token), user_id=user.id, code_hash="-", expires_at=now + LINK_TTL,
                        ip=ip, user_agent=ua, purpose="tglink")
    session.add(ch)
    return token, ch.expires_at


async def alert_superadmins(session: AsyncSession, *, type: str, title: str, body: str, params: dict | None = None,
                            exclude: int | None = None, entity_type: str | None = "user",
                            entity_id: int | None = None) -> None:
    """A security event every superadmin must see: in Cora and, when linked, in their Telegram."""
    from app.modules.notifications.service import notify

    admins = (await session.scalars(select(User).where(User.is_superadmin.is_(True), User.is_active.is_(True)))).all()
    for a in admins:
        if a.id == exclude:
            continue
        await notify(session, user_id=a.id, type=type, title=title, body=body, params=params or {},
                     entity_type=entity_type, entity_id=entity_id)
        tg_message(session, a, ALERT_TEXTS, text=body)


ALERT_TEXTS = {
    "uz": "🛡 Cora xavfsizlik: {text}",
    "tg": "🛡 Амнияти Cora: {text}",
    "ru": "🛡 Безопасность Cora: {text}",
    "en": "🛡 Cora security: {text}",
}
