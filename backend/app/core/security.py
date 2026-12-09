import uuid
from datetime import datetime, timedelta

import bcrypt
import jwt

from app.core.config import get_settings
from app.core.db import utcnow
from app.core.errors import AuthError


def hash_password(password: str) -> str:
    return bcrypt.hashpw(password.encode(), bcrypt.gensalt()).decode()


def verify_password(password: str, password_hash: str | None) -> bool:
    if not password_hash:
        return False
    try:
        return bcrypt.checkpw(password.encode(), password_hash.encode())
    except ValueError:
        return False


def _encode(payload: dict) -> str:
    s = get_settings()
    return jwt.encode(payload, s.jwt_secret, algorithm=s.jwt_algorithm)


def create_access_token(user_id: int, sid: str | None = None) -> tuple[str, datetime]:
    s = get_settings()
    now = utcnow()
    exp = now + timedelta(minutes=s.access_token_ttl_minutes)
    payload = {"sub": str(user_id), "type": "access", "iat": now, "exp": exp}
    if sid:
        payload["sid"] = sid  # the device session: ending it ends this token at once
    token = _encode(payload)
    return token, exp


def create_refresh_token(user_id: int) -> tuple[str, str, datetime]:
    s = get_settings()
    now = utcnow()
    exp = now + timedelta(days=s.refresh_token_ttl_days)
    jti = uuid.uuid4().hex
    token = _encode({"sub": str(user_id), "type": "refresh", "jti": jti, "iat": now, "exp": exp})
    return token, jti, exp


CLOCK_LEEWAY = 30  # seconds


def decode_token(token: str, expected_type: str) -> dict:
    s = get_settings()
    try:
        # A little clock tolerance: PyJWT refuses a token "issued in the future", and a container clock
        # that steps back by a moment would otherwise log people out at random.
        payload = jwt.decode(token, s.jwt_secret, algorithms=[s.jwt_algorithm], leeway=CLOCK_LEEWAY)
    except jwt.ExpiredSignatureError as exc:
        raise AuthError("Token expired", code="token_expired") from exc
    except jwt.PyJWTError as exc:
        raise AuthError("Invalid token", code="invalid_token") from exc
    if payload.get("type") != expected_type:
        raise AuthError("Wrong token type", code="invalid_token")
    return payload
