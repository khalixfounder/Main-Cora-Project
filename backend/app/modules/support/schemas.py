from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

from app.core.schemas import ORMModel

TicketStatus = Literal["open", "in_progress", "resolved", "closed"]


class TicketOut(ORMModel):
    id: int
    conversation_id: str
    title: str
    contact_name: str | None
    phone: str | None
    channel: str | None
    problem: str | None
    status: str
    responsible_id: int | None
    customer_id: int | None
    customer_name: str | None = None
    manager_name: str | None
    conversation_url: str | None
    extra: dict
    resolved_at: datetime | None
    last_message_at: datetime | None
    created_at: datetime
    updated_at: datetime


class TicketUpdate(BaseModel):
    status: TicketStatus | None = None
    responsible_id: int | None = None


class MessageOut(ORMModel):
    id: int
    role: str
    text: str
    sent_at: datetime


class SendIn(BaseModel):
    text: str = Field(min_length=1, max_length=3000)
