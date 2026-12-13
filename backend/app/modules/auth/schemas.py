from datetime import datetime
from typing import Literal

from pydantic import BaseModel, EmailStr, Field, model_validator

from app.core.schemas import ORMModel


class LoginIn(BaseModel):
    login: str = Field(description="Email yoki telefon")
    password: str


class GoogleIn(BaseModel):
    credential: str = Field(min_length=20, max_length=4096, description="Google Sign-In ID token")


class RefreshIn(BaseModel):
    refresh_token: str


class TokenPair(BaseModel):
    access_token: str
    refresh_token: str
    token_type: str = "bearer"
    access_expires_at: datetime


class LoginOut(BaseModel):
    """Tokens, or (when a Telegram code is needed) the challenge to answer at /auth/login/2fa."""

    access_token: str | None = None
    refresh_token: str | None = None
    token_type: str = "bearer"
    access_expires_at: datetime | None = None
    twofa: dict | None = None


class CodeIn(BaseModel):
    challenge: str = Field(min_length=10, max_length=64)
    code: str = Field(pattern=r"^\s*\d{6}\s*$")


class ChallengeIn(BaseModel):
    challenge: str = Field(min_length=10, max_length=64)


class ForgotIn(BaseModel):
    login: str = Field(min_length=1, max_length=254, description="Email yoki telefon")


class ResetIn(BaseModel):
    challenge: str = Field(min_length=10, max_length=64)
    reset_token: str = Field(min_length=20, max_length=100)
    new_password: str = Field(min_length=8, max_length=128)


class PasswordChange(BaseModel):
    current_password: str = Field(max_length=128)
    new_password: str = Field(min_length=8, max_length=128)


class TwoFAToggle(BaseModel):
    enabled: bool
    password: str = Field(max_length=128)


class TeamIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)


class TeamOut(ORMModel):
    id: int
    name: str


class UserOut(ORMModel):
    id: int
    full_name: str
    email: str | None
    phone: str | None
    is_active: bool
    is_superadmin: bool
    team_id: int | None
    region: str | None
    tg_id: int | None
    language: str
    last_login_at: datetime | None
    created_at: datetime
    twofa_enabled: bool = False


class UserDetail(UserOut):
    role_ids: list[int] = []


LANGUAGES = ("uz", "tg", "ru", "en")
Language = Literal["uz", "tg", "ru", "en"]


class MeUpdate(BaseModel):
    language: Language


class MeOut(BaseModel):
    user: UserOut
    permissions: dict[str, list[str]]
    session_id: str | None = None
    security_warning: str | None = None  # e.g. "link_telegram": the 2FA policy needs it


class UserCreate(BaseModel):
    full_name: str = Field(min_length=1, max_length=200)
    email: EmailStr | None = None
    phone: str | None = Field(default=None, max_length=32)
    password: str = Field(min_length=8, max_length=128)
    team_id: int | None = None
    region: str | None = None
    tg_id: int | None = None
    language: Language = "ru"
    role_ids: list[int] = []

    @model_validator(mode="after")
    def _login_required(self):
        if not self.email and not self.phone:
            raise ValueError("email or phone is required")
        return self


class UserUpdate(BaseModel):
    full_name: str | None = Field(default=None, min_length=1, max_length=200)
    email: EmailStr | None = None
    phone: str | None = Field(default=None, max_length=32)
    password: str | None = Field(default=None, min_length=8, max_length=128)
    is_active: bool | None = None
    team_id: int | None = None
    region: str | None = None
    tg_id: int | None = None
    language: Language | None = None


class UserRolesIn(BaseModel):
    role_ids: list[int]


class PermissionOut(ORMModel):
    code: str
    module: str
    description: str


class Grant(BaseModel):
    code: str
    scope: str = "all"
    conditions: dict = {}


class RoleIn(BaseModel):
    code: str = Field(min_length=2, max_length=64, pattern=r"^[a-z0-9_]+$")
    name: str = Field(min_length=1, max_length=120)
    description: str | None = None
    permissions: list[Grant] = []


class RoleUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=120)
    description: str | None = None


class RoleOut(ORMModel):
    id: int
    code: str
    name: str
    description: str | None
    permissions: list[Grant] = []
    user_count: int = 0
