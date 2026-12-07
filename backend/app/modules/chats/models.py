from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, Index, Text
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
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    read_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
