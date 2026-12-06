from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, Index, String, Text, UniqueConstraint
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base, IdMixin, utcnow


class IntegrationEvent(IdMixin, Base):
    """Every webhook received from an outside system, kept once per idempotency key."""

    __tablename__ = "integration_events"

    source: Mapped[str] = mapped_column(String(32))
    idempotency_key: Mapped[str] = mapped_column(String(200), unique=True)
    event: Mapped[str] = mapped_column(String(64))
    payload: Mapped[dict] = mapped_column(JSONB, default=dict)
    lead_id: Mapped[int | None] = mapped_column(ForeignKey("leads.id", ondelete="SET NULL"))
    received_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class BotMessage(IdMixin, Base):
    """One line of a bot conversation (customer, bot or operator), shown on the lead and the support ticket."""

    __tablename__ = "bot_messages"
    __table_args__ = (
        UniqueConstraint("conversation_id", "digest", name="uq_bot_messages_digest"),
        Index("ix_bot_messages_conv_sent", "conversation_id", "sent_at"),
    )

    conversation_id: Mapped[str] = mapped_column(String(64), index=True)
    role: Mapped[str] = mapped_column(String(16))
    text: Mapped[str] = mapped_column(Text)
    sent_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    digest: Mapped[str] = mapped_column(String(32))
    file_key: Mapped[str | None] = mapped_column(String(32))  # a photo, voice, file... (BotFile.key)
    author: Mapped[str | None] = mapped_column(String(120))  # the person who wrote an operator line


class BotFile(IdMixin, Base):
    """A photo, voice message, video or file in a bot conversation, either way (customer <-> staff)."""

    __tablename__ = "bot_files"

    key: Mapped[str] = mapped_column(String(32), unique=True)
    conversation_id: Mapped[str] = mapped_column(String(64), index=True)
    direction: Mapped[str] = mapped_column(String(8))  # in (from the customer) | out (to the customer)
    kind: Mapped[str] = mapped_column(String(16))  # photo | video | voice | audio | document | animation | video_note
    name: Mapped[str | None] = mapped_column(String(200))
    mime: Mapped[str] = mapped_column(String(100))
    size: Mapped[int] = mapped_column(default=0)
    path: Mapped[str] = mapped_column(String(300))
    created_by_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class BotCommand(IdMixin, Base):
    """Something the Hub wants the bot to do for a customer: send a message, update the lead's status.

    The bot pulls these (it can reach the Hub; the Hub cannot reach the bot) and acknowledges each one.
    """

    __tablename__ = "bot_commands"

    conversation_id: Mapped[str] = mapped_column(String(64), index=True)
    action: Mapped[str] = mapped_column(String(16))  # send | status
    payload: Mapped[dict] = mapped_column(JSONB, default=dict)
    status: Mapped[str] = mapped_column(String(16), default="pending", index=True)  # pending | sent | done | failed
    attempts: Mapped[int] = mapped_column(default=0)
    error: Mapped[str | None] = mapped_column(String(200))
    created_by_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    done_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class IntegrationAccount(Base):
    """An outside lead source (amoCRM, Meta/Instagram): its settings, its encrypted keys and its health."""

    __tablename__ = "integration_accounts"

    provider: Mapped[str] = mapped_column(String(32), primary_key=True)  # amocrm | meta
    enabled: Mapped[bool] = mapped_column(default=False)
    config: Mapped[dict] = mapped_column(JSONB, default=dict)  # non-secret: domain, page id, responsible...
    secrets: Mapped[str | None] = mapped_column(Text)  # secretbox-sealed JSON, never returned by the API
    webhook_token: Mapped[str] = mapped_column(String(64))  # in the amoCRM URL / Meta verify token
    events_count: Mapped[int] = mapped_column(default=0)
    last_event_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_error: Mapped[str | None] = mapped_column(String(300))
    last_error_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    updated_by_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)
