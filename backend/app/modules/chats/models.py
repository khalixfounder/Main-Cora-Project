from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, Index, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base, IdMixin, utcnow


class StaffMessage(IdMixin, Base):
    """One message between two employees inside Cora (the team chat)."""

    __tablename__ = "staff_messages"
    __table_args__ = (
        Index("ix_staff_messages_pair", "sender_id", "recipient_id", "created_at"),
        Index("ix_staff_messages_unread", "recipient_id", "read_at"),
    )

    sender_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    recipient_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    text: Mapped[str] = mapped_column(Text)
    file_key: Mapped[str | None] = mapped_column(String(32))  # a photo, video, voice or file (BotFile.key)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    read_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class Avatar(IdMixin, Base):
    """A profile photo set in Cora for a chat, a lead, an installation or an employee.

    `subject` is "chat:<conversation>", "lead:<id>", "customer:<id>" or "user:<id>"; the picture
    itself is a stored file (bot_files) reached through a signed link.
    """

    __tablename__ = "avatars"

    subject: Mapped[str] = mapped_column(String(80), unique=True)
    file_key: Mapped[str] = mapped_column(String(32))
    updated_by_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
