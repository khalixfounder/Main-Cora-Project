from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    app_name: str = "Cora Hub"
    environment: str = "dev"

    database_url: str = "postgresql+asyncpg://cora:cora@localhost:5432/cora"
    # The built web app, served by the API itself in a one-container cloud deploy (empty = not served).
    static_dir: str | None = None
    # "null" disables connection pooling (used by tests and one-off scripts).
    db_pool: str = "default"

    jwt_secret: str = "change-me-in-production"
    jwt_algorithm: str = "HS256"
    # Short-lived access token (renewed silently with the refresh token); refresh 30 days, idle limit in settings.
    access_token_ttl_minutes: int = 30
    refresh_token_ttl_days: int = 30

    cors_origins: list[str] = ["http://localhost:3000"]
    # API requests per minute for one signed-in session (anonymous: a quarter of it per address; 0 = no limit).
    # Sign-in and password reset have their own much stricter limits.
    rate_limit_per_minute: int = 3000
    # Reverse proxies in front of the API that append to X-Forwarded-For (nginx = 1). The client address is
    # read that many hops from the right, so a forged header sent by the client itself is ignored.
    trusted_proxies: int = 1

    # In-process job runner for F1 (overdue payments, reminders).
    # Replaced by Celery beat in F2.
    scheduler_enabled: bool = True
    scheduler_interval_seconds: int = 60

    timezone: str = "Asia/Dushanbe"

    superadmin_email: str | None = None
    superadmin_phone: str | None = None
    superadmin_password: str | None = None
    superadmin_name: str = "Superadmin"

    # Shared secret with the Cora AI Telegram bot (its CRM_WEBHOOK_SECRET). Empty = webhook off.
    bot_webhook_secret: str | None = None
    # The Cora bot's @username: staff link their Telegram with t.me/<bot_username>?start=link_<token>.
    bot_username: str = "Cora_tj_bot"
    # Photos, voice messages and files of bot conversations.
    files_dir: str = "/app/data/bot_files"


WEAK_SECRETS = {"", "change-me-in-production", "secret", "changeme", "test-secret"}


@lru_cache
def get_settings() -> Settings:
    s = Settings()
    # Cloud databases hand out postgres:// or postgresql:// URLs: use the async driver for them.
    for prefix in ("postgres://", "postgresql://"):
        if s.database_url.startswith(prefix):
            s.database_url = "postgresql+asyncpg://" + s.database_url[len(prefix):]
    if s.environment in ("prod", "production") and (s.jwt_secret in WEAK_SECRETS or len(s.jwt_secret) < 32):
        raise RuntimeError("JWT_SECRET must be a long random value in production (32+ characters)")
    return s
