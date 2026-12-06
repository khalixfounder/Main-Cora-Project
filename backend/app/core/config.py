from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    app_name: str = "Cora Hub"
    environment: str = "dev"

    database_url: str = "postgresql+asyncpg://cora:cora@localhost:5432/cora"
    # "null" disables connection pooling (used by tests and one-off scripts).
    db_pool: str = "default"

    jwt_secret: str = "change-me-in-production"
    jwt_algorithm: str = "HS256"
    # TZ M1: session 24 hours, refresh 30 days.
    access_token_ttl_minutes: int = 60 * 24
    refresh_token_ttl_days: int = 30

    cors_origins: list[str] = ["http://localhost:3000"]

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
    # Photos, voice messages and files of bot conversations.
    files_dir: str = "/app/data/bot_files"


@lru_cache
def get_settings() -> Settings:
    return Settings()
