from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, Query
from sqlalchemy import and_, func, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.db import get_session, utcnow
from app.core.deps import Principal, require, scope_filter
from app.core.errors import BusinessRuleError, Conflict, NotFound, PermissionDenied
from app.core.query import like, paginate
from app.core.schemas import Page, Pagination
from app.modules.audit.service import record, snapshot
from app.modules.crm import schemas as s
from app.modules.crm import service
from app.modules.crm.models import Lead, LeadEvent, Pipeline, PipelineStage, Task
from app.modules.customers.models import Customer
from app.modules.customers.service import create_customer, ensure_user, get_customer_scoped
from app.modules.notifications.service import notify

pipelines_router = APIRouter(tags=["pipelines"])
leads_router = APIRouter(prefix="/leads", tags=["leads"])
tasks_router = APIRouter(prefix="/tasks", tags=["tasks"])


# ---------------------------------------------------------------- pipelines


async def _pipeline_out(session: AsyncSession, pipeline: Pipeline) -> s.PipelineOut:
    stages = (
        await session.scalars(
            select(PipelineStage).where(PipelineStage.pipeline_id == pipeline.id).order_by(PipelineStage.position, PipelineStage.id)
        )
    ).all()
    out = s.PipelineOut.model_validate(pipeline)
    out.stages = [s.StageOut.model_validate(st) for st in stages]
    return out


async def _clear_default(session: AsyncSession, keep_id: int) -> None:
    await session.execute(update(Pipeline).where(Pipeline.id != keep_id).values(is_default=False))


@pipelines_router.get("/pipelines", response_model=list[s.PipelineOut])
async def list_pipelines(
    include_archived: bool = False,
    _: Principal = Depends(require("leads.view")),
    session: AsyncSession = Depends(get_session),
):
    stmt = select(Pipeline).order_by(Pipeline.position, Pipeline.id)
    if not include_archived:
        stmt = stmt.where(Pipeline.archived_at.is_(None))
    return [await _pipeline_out(session, p) for p in (await session.scalars(stmt)).all()]


@pipelines_router.post("/pipelines", response_model=s.PipelineOut, status_code=201)
async def create_pipeline(
    data: s.PipelineIn,
    principal: Principal = Depends(require("pipelines.manage")),
    session: AsyncSession = Depends(get_session),
):
    if not any(st.kind == "open" for st in data.stages):
        raise BusinessRuleError("A pipeline needs an open stage", code="no_open_stage")
    position = (await session.scalar(select(func.max(Pipeline.position)))) or 0
    pipeline = Pipeline(name=data.name, is_default=data.is_default, position=position + 1)
    session.add(pipeline)
    await session.flush()
    for i, st in enumerate(data.stages):
        session.add(PipelineStage(pipeline_id=pipeline.id, position=i, **st.model_dump()))
    if data.is_default:
        await _clear_default(session, pipeline.id)
    record(session, actor_id=principal.id, action="pipeline.create", entity=pipeline,
           after={**snapshot(pipeline), "stages": [st.model_dump() for st in data.stages]})
    await session.commit()
    return await _pipeline_out(session, pipeline)


@pipelines_router.patch("/pipelines/{pipeline_id}", response_model=s.PipelineOut)
async def update_pipeline(
    pipeline_id: int,
    data: s.PipelineUpdate,
    principal: Principal = Depends(require("pipelines.manage")),
    session: AsyncSession = Depends(get_session),
):
    pipeline = await service.get_pipeline(session, pipeline_id)
    before = snapshot(pipeline)
    changes = data.model_dump(exclude_unset=True)
    archived = changes.pop("archived", None)
    for key, value in changes.items():
        setattr(pipeline, key, value)
    if archived is not None:
        pipeline.archived_at = utcnow() if archived else None
    if pipeline.is_default:
        await _clear_default(session, pipeline.id)
    record(session, actor_id=principal.id, action="pipeline.update", entity=pipeline, before=before, after=snapshot(pipeline))
    await session.commit()
    return await _pipeline_out(session, pipeline)


@pipelines_router.post("/pipelines/{pipeline_id}/stages", response_model=s.StageOut, status_code=201)
async def add_stage(
    pipeline_id: int,
    data: s.StageIn,
    principal: Principal = Depends(require("pipelines.manage")),
    session: AsyncSession = Depends(get_session),
):
    await service.get_pipeline(session, pipeline_id)
    position = await session.scalar(
        select(func.max(PipelineStage.position)).where(PipelineStage.pipeline_id == pipeline_id)
    )
    stage = PipelineStage(pipeline_id=pipeline_id, position=(position or 0) + 1, **data.model_dump())
    session.add(stage)
    await session.flush()
    record(session, actor_id=principal.id, action="stage.create", entity=stage, after=snapshot(stage))
    await session.commit()
    return stage


@pipelines_router.put("/pipelines/{pipeline_id}/stages/order", response_model=s.PipelineOut)
async def reorder_stages(
    pipeline_id: int,
    data: s.StageOrderIn,
    principal: Principal = Depends(require("pipelines.manage")),
    session: AsyncSession = Depends(get_session),
):
    pipeline = await service.get_pipeline(session, pipeline_id)
    stages = {
        st.id: st
        for st in await session.scalars(select(PipelineStage).where(PipelineStage.pipeline_id == pipeline_id))
    }
    if set(data.stage_ids) != set(stages) or len(data.stage_ids) != len(stages):
        raise BusinessRuleError("stage_ids must list every stage of the pipeline once", code="bad_stage_order")
    for i, sid in enumerate(data.stage_ids):
        stages[sid].position = i
    record(session, actor_id=principal.id, action="stage.reorder", entity=pipeline, after={"stage_ids": data.stage_ids})
    await session.commit()
    return await _pipeline_out(session, pipeline)


@pipelines_router.patch("/pipeline-stages/{stage_id}", response_model=s.StageOut)
async def update_stage(
    stage_id: int,
    data: s.StageUpdate,
    principal: Principal = Depends(require("pipelines.manage")),
    session: AsyncSession = Depends(get_session),
):
    stage = await service.get_stage(session, stage_id)
    before = snapshot(stage)
    changes = data.model_dump(exclude_unset=True)
    if changes.get("kind") and changes["kind"] != stage.kind:
        others_open = await session.scalar(
            select(func.count()).select_from(PipelineStage).where(
                PipelineStage.pipeline_id == stage.pipeline_id,
                PipelineStage.kind == "open",
                PipelineStage.id != stage.id,
            )
        )
        if stage.kind == "open" and not others_open:
            raise BusinessRuleError("A pipeline needs an open stage", code="no_open_stage")
    for key, value in changes.items():
        setattr(stage, key, value)
    if "kind" in changes:
        # Keep lead.status consistent with the stage kind.
        await session.execute(update(Lead).where(Lead.stage_id == stage.id).values(status=stage.kind))
    record(session, actor_id=principal.id, action="stage.update", entity=stage, before=before, after=snapshot(stage))
    await session.commit()
    return stage


@pipelines_router.delete("/pipeline-stages/{stage_id}", status_code=204)
async def delete_stage(
    stage_id: int,
    principal: Principal = Depends(require("pipelines.manage")),
    session: AsyncSession = Depends(get_session),
):
    stage = await service.get_stage(session, stage_id)
    used = await session.scalar(select(func.count()).select_from(Lead).where(Lead.stage_id == stage.id))
    if used:
        raise BusinessRuleError("Move the leads out of this stage first", code="stage_in_use", details={"leads": used})
    if stage.kind == "open":
        others_open = await session.scalar(
            select(func.count()).select_from(PipelineStage).where(
                PipelineStage.pipeline_id == stage.pipeline_id, PipelineStage.kind == "open", PipelineStage.id != stage.id
            )
        )
        if not others_open:
            raise BusinessRuleError("A pipeline needs an open stage", code="no_open_stage")
    record(session, actor_id=principal.id, action="stage.delete", entity=stage, before=snapshot(stage))
    await session.delete(stage)
    await session.commit()


def _lead_filters(stmt, *, pipeline_id, stage_id, status, responsible_id, source, region, product, q, archived):
    if pipeline_id:
        stmt = stmt.where(Lead.pipeline_id == pipeline_id)
    if stage_id:
        stmt = stmt.where(Lead.stage_id == stage_id)
    if status:
        stmt = stmt.where(Lead.status == status)
    if responsible_id:
        stmt = stmt.where(Lead.responsible_id == responsible_id)
    if source:
        stmt = stmt.where(Lead.source == source)
    if region:
        stmt = stmt.where(Lead.region == region)
    if product:
        stmt = stmt.where(Lead.product_interest == product)
    if q:
        pattern = like(q)
        stmt = stmt.where(
            or_(Lead.title.ilike(pattern), Lead.contact_name.ilike(pattern), Lead.phone.ilike(pattern),
                Lead.company.ilike(pattern))
        )
    stmt = stmt.where(Lead.archived_at.is_not(None) if archived else Lead.archived_at.is_(None))
    return stmt


@pipelines_router.get("/pipelines/{pipeline_id}/board", response_model=s.BoardOut)
async def board(
    pipeline_id: int,
    responsible_id: int | None = None,
    source: str | None = None,
    region: str | None = None,
    q: str | None = None,
    per_stage: int = Query(50, ge=1, le=200),
    principal: Principal = Depends(require("leads.view")),
    session: AsyncSession = Depends(get_session),
):
    """Kanban view: each stage with its newest leads and a total count."""
    pipeline = await service.get_pipeline(session, pipeline_id)
    pout = await _pipeline_out(session, pipeline)
    columns = []
    for stage in pout.stages:
        stmt = _lead_filters(
            select(Lead).where(scope_filter(principal, "leads.view", Lead.responsible_id, Lead.region)),
            pipeline_id=None, stage_id=stage.id, status=None, responsible_id=responsible_id, source=source,
            region=region, product=None, q=q, archived=False,
        )
        total = await session.scalar(select(func.count()).select_from(stmt.subquery()))
        leads = (await session.scalars(stmt.order_by(Lead.updated_at.desc()).limit(per_stage))).all()
        columns.append(s.BoardColumn(stage=stage, total=total or 0, leads=[s.LeadOut.model_validate(x) for x in leads]))
    return s.BoardOut(pipeline=pout, columns=columns)


# -------------------------------------------------------------------- leads


@leads_router.get("", response_model=Page[s.LeadOut])
async def list_leads(
    pipeline_id: int | None = None,
    stage_id: int | None = None,
    status: s.LeadStatus | None = None,
    responsible_id: int | None = None,
    source: str | None = None,
    region: str | None = None,
    product: str | None = None,
    q: str | None = None,
    archived: bool = False,
    created_from: datetime | None = None,
    created_to: datetime | None = None,
    page: Pagination = Depends(),
    principal: Principal = Depends(require("leads.view")),
    session: AsyncSession = Depends(get_session),
):
    stmt = select(Lead).where(scope_filter(principal, "leads.view", Lead.responsible_id, Lead.region))
    stmt = _lead_filters(
        stmt, pipeline_id=pipeline_id, stage_id=stage_id, status=status, responsible_id=responsible_id,
        source=source, region=region, product=product, q=q, archived=archived,
    )
    if created_from:
        stmt = stmt.where(Lead.created_at >= created_from)
    if created_to:
        stmt = stmt.where(Lead.created_at < created_to)
    return await paginate(session, stmt.order_by(Lead.id.desc()), page, s.LeadOut)


@leads_router.post("", response_model=s.LeadOut, status_code=201)
async def create_lead(
    data: s.LeadCreate,
    principal: Principal = Depends(require("leads.create")),
    session: AsyncSession = Depends(get_session),
):
    payload = data.model_dump()
    if payload.get("responsible_id") not in (None, principal.id) and not principal.has("leads.assign"):
        raise PermissionDenied("Assigning to someone else needs leads.assign", details={"permission": "leads.assign"})
    if data.amo_id and await session.scalar(select(Lead.id).where(Lead.amo_id == data.amo_id)):
        raise Conflict("Lead with this amo_id exists", code="lead_exists")
    lead = await service.create_lead(session, principal, payload)
    await session.commit()
    return lead


@leads_router.post("/bulk")
async def bulk_leads(
    data: s.BulkIn,
    principal: Principal = Depends(require("leads.view")),
    session: AsyncSession = Depends(get_session),
) -> dict:
    permission = {"move_stage": "leads.edit", "assign": "leads.assign", "archive": "leads.delete", "delete": "leads.delete"}[data.action]
    if not principal.has(permission):
        raise PermissionDenied(details={"permission": permission})
    leads = (
        await session.scalars(
            select(Lead)
            .where(Lead.id.in_(data.lead_ids), scope_filter(principal, permission, Lead.responsible_id, Lead.region))
            .with_for_update()
        )
    ).all()
    stage = await service.get_stage(session, data.stage_id) if data.action == "move_stage" else None
    if data.action == "assign":
        await ensure_user(session, data.responsible_id)
    changed = 0
    for lead in leads:
        before = snapshot(lead)
        if data.action == "move_stage":
            if stage.pipeline_id != lead.pipeline_id:
                continue
            await service.change_stage(session, lead, stage, principal.id)
        elif data.action == "assign":
            await service.change_responsible(session, lead, data.responsible_id, principal.id)
        elif data.action == "delete":
            record(session, actor_id=principal.id, action="lead.delete", entity=lead, before=before)
            await session.delete(lead)
            changed += 1
            continue
        elif lead.archived_at is None:
            lead.archived_at = utcnow()
            service.add_event(session, lead, "archived", principal.id)
        if record(session, actor_id=principal.id, action=f"lead.bulk.{data.action}", entity=lead,
                  before=before, after=snapshot(lead)):
            changed += 1
    await session.commit()
    return {"requested": len(data.lead_ids), "found": len(leads), "changed": changed}


@leads_router.get("/{lead_id}", response_model=s.LeadOut)
async def get_lead(
    lead_id: int,
    principal: Principal = Depends(require("leads.view")),
    session: AsyncSession = Depends(get_session),
):
    return await service.get_lead_scoped(session, principal, lead_id, "leads.view")


@leads_router.patch("/{lead_id}", response_model=s.LeadOut)
async def update_lead(
    lead_id: int,
    data: s.LeadUpdate,
    principal: Principal = Depends(require("leads.edit")),
    session: AsyncSession = Depends(get_session),
):
    lead = await service.get_lead_scoped(session, principal, lead_id, "leads.edit", lock=True)
    changes = data.model_dump(exclude_unset=True)
    before = snapshot(lead)

    responsible_id = changes.pop("responsible_id", None)
    pipeline_id = changes.pop("pipeline_id", None)
    stage_id = changes.pop("stage_id", None)
    if "extra" in changes and changes["extra"] is None:
        changes["extra"] = {}

    field_changes = {k: v for k, v in changes.items() if getattr(lead, k) != v}
    for key, value in field_changes.items():
        setattr(lead, key, value)
    if field_changes:
        service.add_event(session, lead, "updated", principal.id, fields=sorted(field_changes))

    if pipeline_id is not None or stage_id is not None:
        target_pipeline = pipeline_id or (None if stage_id else lead.pipeline_id)
        stage = await service.resolve_stage(session, target_pipeline, stage_id)
        await service.change_stage(session, lead, stage, principal.id)

    if responsible_id is not None and responsible_id != lead.responsible_id:
        if not principal.has("leads.assign"):
            raise PermissionDenied("Changing responsible needs leads.assign", details={"permission": "leads.assign"})
        await service.change_responsible(session, lead, responsible_id, principal.id)

    record(session, actor_id=principal.id, action="lead.update", entity=lead, before=before, after=snapshot(lead))
    await session.commit()
    return lead


@leads_router.delete("/{lead_id}", status_code=204)
async def archive_lead(
    lead_id: int,
    permanent: bool = False,
    principal: Principal = Depends(require("leads.delete")),
    session: AsyncSession = Depends(get_session),
):
    """Archive a lead, or with permanent=true remove it with its history and tasks."""
    lead = await service.get_lead_scoped(session, principal, lead_id, "leads.delete", lock=True)
    if permanent:
        record(session, actor_id=principal.id, action="lead.delete", entity=lead, before=snapshot(lead))
        await session.delete(lead)
        await session.commit()
        return
    if lead.archived_at is None:
        before = snapshot(lead)
        lead.archived_at = utcnow()
        service.add_event(session, lead, "archived", principal.id)
        record(session, actor_id=principal.id, action="lead.archive", entity=lead, before=before, after=snapshot(lead))
        await session.commit()


@leads_router.get("/{lead_id}/events", response_model=list[s.LeadEventOut])
async def lead_events(
    lead_id: int,
    principal: Principal = Depends(require("leads.view")),
    session: AsyncSession = Depends(get_session),
):
    await service.get_lead_scoped(session, principal, lead_id, "leads.view")
    return (
        await session.scalars(select(LeadEvent).where(LeadEvent.lead_id == lead_id).order_by(LeadEvent.id.desc()))
    ).all()


@leads_router.post("/{lead_id}/notes", response_model=s.LeadEventOut, status_code=201)
async def add_note(
    lead_id: int,
    data: s.NoteIn,
    principal: Principal = Depends(require("leads.edit")),
    session: AsyncSession = Depends(get_session),
):
    lead = await service.get_lead_scoped(session, principal, lead_id, "leads.edit", lock=True)
    event = LeadEvent(lead_id=lead.id, type="note", actor_id=principal.id, payload={"text": data.text, "kind": data.kind})
    session.add(event)
    lead.last_touch_at = utcnow()
    await session.commit()
    return event


@leads_router.post("/{lead_id}/convert")
async def convert_lead(
    lead_id: int,
    data: s.ConvertIn,
    principal: Principal = Depends(require("leads.convert")),
    session: AsyncSession = Depends(get_session),
) -> dict:
    """Lead -> customer in one step (TZ M2); the customer card is created in M3."""
    if not principal.has("customers.create"):
        raise PermissionDenied(details={"permission": "customers.create"})
    lead = await service.get_lead_scoped(session, principal, lead_id, "leads.convert", lock=True)
    if lead.customer_id is not None:
        raise Conflict("Lead already converted", code="lead_converted", details={"customer_id": lead.customer_id})
    before = snapshot(lead)
    payload = data.model_dump(exclude_unset=True)
    customer_data = {
        "business_name": payload.pop("business_name", None) or lead.company or lead.title,
        "owner_name": lead.contact_name,
        "phone": lead.phone,
        "email": lead.email,
        "region": lead.region,
        "product": lead.product_interest,
        "attached_user_id": payload.pop("attached_user_id", None) or lead.responsible_id,
        "amo_id": None,
        **payload,
    }
    customer = await create_customer(session, principal, customer_data)
    lead.customer_id = customer.id
    won = await service.first_stage(session, lead.pipeline_id, "won")
    if won is not None:
        await service.change_stage(session, lead, won, principal.id)
    else:
        lead.status = "won"
    service.add_event(session, lead, "converted", principal.id, customer_id=customer.id)
    record(session, actor_id=principal.id, action="lead.convert", entity=lead, before=before, after=snapshot(lead))
    await session.commit()
    return {"lead_id": lead.id, "customer_id": customer.id}


# -------------------------------------------------------------------- tasks


async def _get_task_scoped(session, principal, task_id: int, permission: str) -> Task:
    task = await session.scalar(
        select(Task).where(Task.id == task_id, scope_filter(principal, permission, Task.responsible_id)).with_for_update()
    )
    if task is None:
        raise NotFound("Task not found", code="task_not_found")
    return task


def _task_filters(stmt, principal, *, responsible_id=None, mine=False, lead_id=None, customer_id=None, q=None):
    stmt = stmt.where(scope_filter(principal, "tasks.view", Task.responsible_id))
    if mine:
        stmt = stmt.where(Task.responsible_id == principal.id)
    elif responsible_id:
        stmt = stmt.where(Task.responsible_id == responsible_id)
    if lead_id:
        stmt = stmt.where(Task.lead_id == lead_id)
    if customer_id:
        stmt = stmt.where(Task.customer_id == customer_id)
    if q and q.strip():
        p = like(q.strip())
        stmt = stmt.where(or_(Task.title.ilike(p), Task.description.ilike(p), Task.result.ilike(p)))
    return stmt


def _day_bounds() -> tuple[datetime, datetime]:
    """Today in the company's time zone, as UTC bounds."""
    now = datetime.now(ZoneInfo(get_settings().timezone))
    start = now.replace(hour=0, minute=0, second=0, microsecond=0)
    return start.astimezone(UTC), (start + timedelta(days=1)).astimezone(UTC)


@tasks_router.get("", response_model=Page[s.TaskOut])
async def list_tasks(
    status: str | None = Query("open", pattern="^(open|done|cancelled|all|overdue|today)$"),
    responsible_id: int | None = None,
    lead_id: int | None = None,
    customer_id: int | None = None,
    due_before: datetime | None = None,
    mine: bool = False,
    q: str | None = None,
    page: Pagination = Depends(),
    principal: Principal = Depends(require("tasks.view")),
    session: AsyncSession = Depends(get_session),
):
    stmt = _task_filters(select(Task), principal, responsible_id=responsible_id, mine=mine,
                         lead_id=lead_id, customer_id=customer_id, q=q)
    now = utcnow()
    if status == "overdue":
        stmt = stmt.where(Task.status == "open", Task.due_at < now)
    elif status == "today":
        start, end = _day_bounds()
        stmt = stmt.where(Task.status == "open", Task.due_at >= start, Task.due_at < end)
    elif status and status != "all":
        stmt = stmt.where(Task.status == status)
    if due_before:
        stmt = stmt.where(Task.due_at < due_before)
    if status == "done":
        stmt = stmt.order_by(Task.completed_at.desc().nulls_last(), Task.id.desc())
    elif status == "all":
        stmt = stmt.order_by((Task.status != "open"), Task.due_at.asc().nulls_last(), Task.id.desc())
    else:
        stmt = stmt.order_by(Task.due_at.asc().nulls_last(), Task.id)
    out = await paginate(session, stmt, page, s.TaskOut)
    await _name_links(session, out["items"])
    return out


async def _name_links(session: AsyncSession, items: list) -> None:
    """Put the lead's and the installation's name next to their ids."""
    lead_ids = {t.lead_id for t in items if t.lead_id}
    cust_ids = {t.customer_id for t in items if t.customer_id}
    leads = dict((await session.execute(select(Lead.id, Lead.title).where(Lead.id.in_(lead_ids)))).all()) if lead_ids else {}
    custs = dict((await session.execute(
        select(Customer.id, Customer.business_name).where(Customer.id.in_(cust_ids)))).all()) if cust_ids else {}
    for t in items:
        t.lead_title = leads.get(t.lead_id)
        t.customer_name = custs.get(t.customer_id)


@tasks_router.get("/summary")
async def tasks_summary(
    responsible_id: int | None = None,
    mine: bool = False,
    principal: Principal = Depends(require("tasks.view")),
    session: AsyncSession = Depends(get_session),
) -> dict:
    """Counts for the task board and how each teammate is doing."""
    now = utcnow()
    start, end = _day_bounds()
    week = now - timedelta(days=7)
    is_open = Task.status == "open"
    late = and_(is_open, Task.due_at < now)
    stmt = _task_filters(select(
        Task.responsible_id,
        func.count().filter(is_open).label("open"),
        func.count().filter(late).label("overdue"),
        func.count().filter(is_open, Task.due_at >= start, Task.due_at < end).label("today"),
        func.count().filter(Task.status == "done").label("done"),
        func.count().filter(Task.status == "done", Task.completed_at >= week).label("done_week"),
        func.count().filter(Task.status == "done", Task.completed_at <= Task.due_at).label("on_time"),
        func.count().filter(Task.status == "done", Task.due_at.is_not(None)).label("done_due"),
    ), principal, responsible_id=responsible_id, mine=mine).group_by(Task.responsible_id)
    rows = (await session.execute(stmt)).all()
    keys = ("open", "overdue", "today", "done", "done_week", "on_time", "done_due")
    total = {k: sum(getattr(r, k) for r in rows) for k in keys}
    people = sorted(({"user_id": r.responsible_id, **{k: getattr(r, k) for k in keys}} for r in rows),
                    key=lambda p: (-p["done_week"], -p["done"], p["overdue"]))
    total["on_time_pct"] = round(100 * total["on_time"] / total["done_due"]) if total["done_due"] else None
    return {**total, "people": people}


@tasks_router.post("", response_model=s.TaskOut, status_code=201)
async def create_task(
    data: s.TaskCreate,
    principal: Principal = Depends(require("tasks.manage")),
    session: AsyncSession = Depends(get_session),
):
    responsible_id = data.responsible_id or principal.id
    if responsible_id != principal.id and principal.scopes("tasks.manage") == {"own"}:
        raise PermissionDenied("You can only create tasks for yourself", details={"permission": "tasks.manage"})
    await ensure_user(session, responsible_id)
    lead = None
    if data.lead_id:
        lead = await service.get_lead_scoped(session, principal, data.lead_id, "leads.view")
    if data.customer_id:
        await get_customer_scoped(session, principal, data.customer_id, "customers.view")
    task = Task(**data.model_dump(exclude={"responsible_id"}), responsible_id=responsible_id, created_by_id=principal.id)
    session.add(task)
    await session.flush()
    if lead is not None:
        service.add_event(session, lead, "task_created", principal.id, task_id=task.id, title=task.title,
                          due_at=task.due_at.isoformat() if task.due_at else None)
    record(session, actor_id=principal.id, action="task.create", entity=task, after=snapshot(task))
    if responsible_id != principal.id:
        await notify(session, user_id=responsible_id, type="task.assigned", title=f"Новая задача: {task.title}",
                     params={"name": task.title},
                     entity_type="task", entity_id=task.id)
    await session.commit()
    return task


@tasks_router.patch("/{task_id}", response_model=s.TaskOut)
async def update_task(
    task_id: int,
    data: s.TaskUpdate,
    principal: Principal = Depends(require("tasks.manage")),
    session: AsyncSession = Depends(get_session),
):
    task = await _get_task_scoped(session, principal, task_id, "tasks.manage")
    changes = data.model_dump(exclude_unset=True)
    if "responsible_id" in changes:
        if changes["responsible_id"] is None:
            raise BusinessRuleError("Task needs a responsible user", code="responsible_required")
        await ensure_user(session, changes["responsible_id"])
    before = snapshot(task)
    for key, value in changes.items():
        setattr(task, key, value)
    record(session, actor_id=principal.id, action="task.update", entity=task, before=before, after=snapshot(task))
    await session.commit()
    return task


@tasks_router.delete("/{task_id}", status_code=204)
async def delete_task(
    task_id: int,
    principal: Principal = Depends(require("tasks.manage")),
    session: AsyncSession = Depends(get_session),
):
    """Remove a task made by mistake. With "own" rights only a task you created yourself; the journal keeps a copy."""
    task = await _get_task_scoped(session, principal, task_id, "tasks.manage")
    if principal.scopes("tasks.manage") == {"own"} and task.created_by_id != principal.id:
        raise PermissionDenied("Only the author can delete this task", code="task_not_author")
    record(session, actor_id=principal.id, action="task.delete", entity=task, before=snapshot(task))
    await session.delete(task)
    await session.commit()


@tasks_router.post("/{task_id}/complete")
async def complete_task(
    task_id: int,
    data: s.TaskComplete | None = None,
    principal: Principal = Depends(require("tasks.manage")),
    session: AsyncSession = Depends(get_session),
) -> dict:
    task = await _get_task_scoped(session, principal, task_id, "tasks.manage")
    follow_up = await service.complete_task(session, principal, task, data.result if data else None)
    await session.commit()
    return {
        "task": s.TaskOut.model_validate(task),
        "next_task": s.TaskOut.model_validate(follow_up) if follow_up else None,
    }
