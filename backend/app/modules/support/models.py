from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, Index, String, Text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base, IdMixin, TimestampMixin

TICKET_STATUSES = ("open", "in_progress", "resolved", "closed")


class SupportTicket(IdMixin, TimestampMixin, Base):
    """A customer's problem report ("🆘 Muammo") from the Cora AI bot."""

    __tablename__ = "support_tickets"
    __table_args__ = (Index("ix_support_status_responsible", "status", "responsible_id"),)

    source: Mapped[str] = mapped_column(String(32), default="cora_bot")
    conversation_id: Mapped[str] = mapped_column(String(64), unique=True)
    title: Mapped[str] = mapped_column(String(200))
    contact_name: Mapped[str | None] = mapped_column(String(200))
    phone: Mapped[str | None] = mapped_column(String(32), index=True)
    channel: Mapped[str | None] = mapped_column(String(32))
    problem: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(16), default="open")
    responsible_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    customer_id: Mapped[int | None] = mapped_column(ForeignKey("customers.id", ondelete="SET NULL"), index=True)
    manager_name: Mapped[str | None] = mapped_column(String(200))
    conversation_url: Mapped[str | None] = mapped_column(String(300))
    extra: Mapped[dict] = mapped_column(JSONB, default=dict)
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_message_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
