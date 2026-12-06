from datetime import timedelta

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.dates import add_months
from app.core.db import utcnow
from app.core.deps import Principal, scope_filter
from app.core.errors import BusinessRuleError, NotFound
from app.modules.audit.service import record, snapshot
from app.modules.crm.models import Lead, LeadEvent, Pipeline, PipelineStage, Task
from app.modules.customers.service import ensure_user
from app.modules.notifications.service import notify


def add_event(session: AsyncSession, lead: Lead, type: str, actor_id: int | None, **payload) -> None:
    session.add(LeadEvent(lead_id=lead.id, type=type, actor_id=actor_id, payload=payload))


async def get_lead_scoped(
    session: AsyncSession, principal: Principal, lead_id: int, permission: str, lock: bool = False
) -> Lead:
    stmt = select(Lead).where(
        Lead.id == lead_id, scope_filter(principal, permission, Lead.responsible_id, Lead.region)
    )
    if lock:
        stmt = stmt.with_for_update()
    lead = await session.scalar(stmt)
    if lead is None:
        raise NotFound("Lead not found", code="lead_not_found")
    return lead


async def default_pipeline(session: AsyncSession) -> Pipeline:
    pipeline = await session.scalar(
        select(Pipeline)
        .where(Pipeline.archived_at.is_(None))
        .order_by(Pipeline.is_default.desc(), Pipeline.position, Pipeline.id)
    )
    if pipeline is None:
        raise BusinessRuleError("No pipeline configured", code="no_pipeline")
    return pipeline


async def get_pipeline(session: AsyncSession, pipeline_id: int) -> Pipeline:
    pipeline = await session.get(Pipeline, pipeline_id)
    if pipeline is None:
        raise NotFound("Pipeline not found", code="pipeline_not_found")
    return pipeline


async def get_stage(session: AsyncSession, stage_id: int) -> PipelineStage:
    stage = await session.get(PipelineStage, stage_id)
    if stage is None:
        raise NotFound("Stage not found", code="stage_not_found")
    return stage


async def first_stage(session: AsyncSession, pipeline_id: int, kind: str = "open") -> PipelineStage | None:
    return await session.scalar(
        select(PipelineStage)
        .where(PipelineStage.pipeline_id == pipeline_id, PipelineStage.kind == kind)
        .order_by(PipelineStage.position, PipelineStage.id)
    )


async def resolve_stage(session: AsyncSession, pipeline_id: int | None, stage_id: int | None) -> PipelineStage:
    if stage_id is not None:
        stage = await get_stage(session, stage_id)
        if pipeline_id is not None and stage.pipeline_id != pipeline_id:
            raise BusinessRuleError("Stage belongs to another pipeline", code="stage_pipeline_mismatch")
        return stage
    pipeline = await get_pipeline(session, pipeline_id) if pipeline_id else await default_pipeline(session)
    stage = await first_stage(session, pipeline.id)
    if stage is None:
        raise BusinessRuleError("Pipeline has no open stage", code="no_open_stage")
    return stage


def apply_stage(lead: Lead, stage: PipelineStage) -> None:
    lead.pipeline_id = stage.pipeline_id
    lead.stage_id = stage.id
    lead.status = stage.kind  # open | won | lost


async def change_stage(session: AsyncSession, lead: Lead, stage: PipelineStage, actor_id: int | None) -> None:
    if stage.id == lead.stage_id:
        return
    old_stage, old_status = lead.stage_id, lead.status
    apply_stage(lead, stage)
    lead.last_touch_at = utcnow()
    add_event(session, lead, "stage_changed", actor_id, from_stage_id=old_stage, to_stage_id=stage.id,
              from_status=old_status, to_status=lead.status)
    if lead.external_source == "cora_bot":
        from app.modules.integrations.outbound import lead_stage_changed  # the customer hears about it through the bot

        await lead_stage_changed(session, lead, stage, actor_id)


async def change_responsible(session: AsyncSession, lead: Lead, user_id: int, actor_id: int | None) -> None:
    if user_id == lead.responsible_id:
        return
    await ensure_user(session, user_id)
    old = lead.responsible_id
    lead.responsible_id = user_id
    add_event(session, lead, "responsible_changed", actor_id, from_user_id=old, to_user_id=user_id)
    if user_id != actor_id:
        await notify(
            session, user_id=user_id, type="lead.assigned", title=f"Вам назначен лид: {lead.title}",
            params={"name": lead.title},
            entity_type="lead", entity_id=lead.id,
        )


async def create_lead(session: AsyncSession, principal: Principal, data: dict) -> Lead:
    note = data.pop("note", None)
    responsible_id = data.pop("responsible_id", None) or principal.id
    await ensure_user(session, responsible_id)
    stage = await resolve_stage(session, data.pop("pipeline_id", None), data.pop("stage_id", None))
    title = data.pop("title", None) or data.get("company") or data.get("contact_name") or data.get("phone")
    if data.get("extra") is None:
        data["extra"] = {}
    lead = Lead(**data, title=title, responsible_id=responsible_id, created_by_id=principal.id)
    apply_stage(lead, stage)
    session.add(lead)
    await session.flush()
    add_event(session, lead, "created", principal.id, source=lead.source, stage_id=stage.id,
              responsible_id=responsible_id)
    if note:
        add_event(session, lead, "note", principal.id, text=note, kind="note")
    record(session, actor_id=principal.id, action="lead.create", entity=lead, after=snapshot(lead))
    # TZ M2: the responsible person is told about a new lead at once.
    await notify(
        session, user_id=responsible_id, type="lead.new", title=f"Новый лид: {lead.title}",
        body=f"Источник: {lead.source}" + (f", {lead.region}" if lead.region else ""),
        params={"name": lead.title, "source": lead.source, "region": lead.region or ""},
        entity_type="lead", entity_id=lead.id,
    )
    return lead


def next_due(task: Task):
    base = task.due_at or utcnow()
    if task.recurrence == "daily":
        return base + timedelta(days=1)
    if task.recurrence == "weekly":
        return base + timedelta(weeks=1)
    if task.recurrence == "monthly":
        return add_months(base, 1)
    return None


async def complete_task(session: AsyncSession, principal: Principal, task: Task, result: str | None = None) -> Task | None:
    if task.status != "open":
        raise BusinessRuleError("Task is not open", code="task_not_open")
    before = snapshot(task)
    task.status = "done"
    task.completed_at = utcnow()
    task.completed_by_id = principal.id
    task.result = (result or "").strip() or None
    record(session, actor_id=principal.id, action="task.complete", entity=task, before=before, after=snapshot(task))
    if task.lead_id:
        lead = await session.get(Lead, task.lead_id)
        if lead:
            lead.last_touch_at = utcnow()
            add_event(session, lead, "task_done", principal.id, task_id=task.id, title=task.title, result=task.result)
    follow_up = None
    due = next_due(task)
    if due is not None:
        follow_up = Task(
            title=task.title, description=task.description, due_at=due, responsible_id=task.responsible_id,
            created_by_id=task.created_by_id, lead_id=task.lead_id, customer_id=task.customer_id,
            recurrence=task.recurrence,
        )
        session.add(follow_up)
        await session.flush()
        record(session, actor_id=principal.id, action="task.create", entity=follow_up, after=snapshot(follow_up),
               meta={"recurring_from": task.id})
    return follow_up
