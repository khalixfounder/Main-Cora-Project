from datetime import datetime
from typing import Literal

from pydantic import BaseModel, EmailStr, Field, model_validator

from app.core.schemas import ORMModel
from app.modules.customers.schemas import Currency, CustomerBase, InstallFee, Provider

StageKind = Literal["open", "won", "lost"]
LeadStatus = Literal["open", "won", "lost"]
Recurrence = Literal["none", "daily", "weekly", "monthly"]


# ---------------------------------------------------------------- pipelines


class StageIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    kind: StageKind = "open"
    color: str | None = Field(default=None, max_length=16)


class StageUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=120)
    kind: StageKind | None = None
    color: str | None = Field(default=None, max_length=16)


class StageOut(ORMModel):
    id: int
    pipeline_id: int
    name: str
    position: int
    kind: str
    color: str | None


class PipelineIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    is_default: bool = False
    stages: list[StageIn] = Field(min_length=1)


class PipelineUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=120)
    position: int | None = None
    is_default: bool | None = None
    archived: bool | None = None


class PipelineOut(ORMModel):
    id: int
    name: str
    position: int
    is_default: bool
    archived_at: datetime | None
    stages: list[StageOut] = []


class StageOrderIn(BaseModel):
    stage_ids: list[int]


# -------------------------------------------------------------------- leads


class LeadFields(BaseModel):
    contact_name: str | None = Field(default=None, max_length=200)
    phone: str | None = Field(default=None, max_length=32)
    email: EmailStr | None = None
    company: str | None = Field(default=None, max_length=200)
    region: str | None = Field(default=None, max_length=80)
    product_interest: str | None = Field(default=None, max_length=32)
    extra: dict | None = None


class LeadCreate(LeadFields):
    title: str | None = Field(default=None, max_length=200, description="Bo'sh bo'lsa: kompaniya yoki kontakt")
    source: str = Field(default="manual", max_length=32)
    pipeline_id: int | None = None
    stage_id: int | None = None
    responsible_id: int | None = Field(default=None, description="Bo'sh bo'lsa, yaratgan xodim")
    amo_id: int | None = None
    note: str | None = Field(default=None, description="Birinchi izoh")

    @model_validator(mode="after")
    def _title(self):
        if not (self.title or self.company or self.contact_name or self.phone):
            raise ValueError("title, company, contact_name or phone is required")
        return self


class LeadUpdate(LeadFields):
    title: str | None = Field(default=None, min_length=1, max_length=200)
    source: str | None = Field(default=None, max_length=32)
    pipeline_id: int | None = None
    stage_id: int | None = None
    responsible_id: int | None = None
    lost_reason: str | None = Field(default=None, max_length=300)


class LeadOut(ORMModel):
    id: int
    title: str
    contact_name: str | None
    phone: str | None
    email: str | None
    company: str | None
    source: str
    region: str | None
    product_interest: str | None
    pipeline_id: int
    stage_id: int
    status: str
    lost_reason: str | None
    responsible_id: int
    created_by_id: int | None
    customer_id: int | None
    sla_due_at: datetime | None
    last_touch_at: datetime | None
    amo_id: int | None
    archived_at: datetime | None
    created_at: datetime
    updated_at: datetime
    origin_tag: str | None = None
    external_source: str | None = None
    extra: dict


class LeadEventOut(ORMModel):
    id: int
    lead_id: int
    type: str
    actor_id: int | None
    payload: dict
    created_at: datetime


class NoteIn(BaseModel):
    text: str = Field(min_length=1, max_length=10000)
    kind: Literal["note", "call", "meeting", "message"] = "note"


class BulkIn(BaseModel):
    lead_ids: list[int] = Field(min_length=1, max_length=500)
    action: Literal["move_stage", "assign", "archive", "delete"]
    stage_id: int | None = None
    responsible_id: int | None = None

    @model_validator(mode="after")
    def _args(self):
        if self.action == "move_stage" and self.stage_id is None:
            raise ValueError("stage_id is required")
        if self.action == "assign" and self.responsible_id is None:
            raise ValueError("responsible_id is required")
        return self


class ConvertIn(CustomerBase):
    business_name: str | None = Field(default=None, max_length=200)
    install_fee: InstallFee | None = None
    install_fee_currency: Currency | None = None
    install_fee_provider: Provider | None = None
    install_fee_account_id: int | None = None
    attached_user_id: int | None = None


class BoardColumn(BaseModel):
    stage: StageOut
    total: int
    leads: list[LeadOut]


class BoardOut(BaseModel):
    pipeline: PipelineOut
    columns: list[BoardColumn]


# -------------------------------------------------------------------- tasks


class TaskCreate(BaseModel):
    title: str = Field(min_length=1, max_length=300)
    description: str | None = None
    due_at: datetime | None = None
    responsible_id: int | None = Field(default=None, description="Bo'sh bo'lsa, yaratgan xodim")
    lead_id: int | None = None
    customer_id: int | None = None
    recurrence: Recurrence = "none"


class TaskComplete(BaseModel):
    result: str | None = Field(default=None, max_length=2000)


class TaskUpdate(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=300)
    description: str | None = None
    due_at: datetime | None = None
    responsible_id: int | None = None
    recurrence: Recurrence | None = None
    status: Literal["open", "cancelled"] | None = None


class TaskOut(ORMModel):
    id: int
    title: str
    description: str | None
    due_at: datetime | None
    responsible_id: int
    created_by_id: int | None
    lead_id: int | None
    customer_id: int | None
    status: str
    recurrence: str
    completed_at: datetime | None
    completed_by_id: int | None
    result: str | None = None
    created_at: datetime
    lead_title: str | None = None
    customer_name: str | None = None
