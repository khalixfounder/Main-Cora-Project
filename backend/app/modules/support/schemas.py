from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field, model_validator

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


class FileOut(BaseModel):
    url: str
    kind: str
    name: str | None
    mime: str
    size: int


class MessageOut(BaseModel):
    id: int
    role: str
    text: str
    sent_at: datetime
    author: str | None = None
    file: FileOut | None = None


class LocationIn(BaseModel):
    lat: float = Field(ge=-90, le=90)
    lng: float = Field(ge=-180, le=180)


class SendIn(BaseModel):
    """A text message, or a map pin (the text then goes as a caption after it)."""

    text: str | None = Field(None, max_length=3000)
    location: LocationIn | None = None

    @model_validator(mode="after")
    def _something(self) -> "SendIn":
        self.text = (self.text or "").strip() or None
        if not self.text and not self.location:
            raise ValueError("Write a message or choose a location")
        return self
