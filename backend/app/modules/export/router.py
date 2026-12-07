"""Full data export to CSV (TZ 11: the right to take your data out)."""

import csv
import io
import json

from fastapi import APIRouter, Depends, Path
from fastapi.responses import StreamingResponse
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db import get_session
from app.core.deps import Principal, get_principal, require, scope_filter
from app.core.errors import PermissionDenied
from app.modules.audit.service import record, snapshot
from app.modules.crm.models import Lead, Task
from app.modules.customers.models import Customer, Payment

router = APIRouter(prefix="/export", tags=["export"])

ENTITIES = {
    "leads": (Lead, "leads.view", lambda p: scope_filter(p, "leads.view", Lead.responsible_id, Lead.region)),
    "customers": (
        Customer, "customers.view",
        lambda p: scope_filter(p, "customers.view", Customer.attached_user_id, Customer.region),
    ),
    "payments": (
        Payment, "payments.view",
        lambda p: Payment.customer_id.in_(
            select(Customer.id).where(scope_filter(p, "payments.view", Customer.attached_user_id, Customer.region))
        ),
    ),
    "tasks": (Task, "tasks.view", lambda p: scope_filter(p, "tasks.view", Task.responsible_id)),
}


def _cell(value):
    if value is None:
        return ""
    if isinstance(value, (dict, list)):
        return json.dumps(value, ensure_ascii=False)
    return value


@router.get("/{entity}.csv")
async def export_csv(
    entity: str = Path(pattern="^(leads|customers|payments|tasks)$"),
    principal: Principal = Depends(require("export.data")),
    session: AsyncSession = Depends(get_session),
):
    model, view_perm, scope = ENTITIES[entity]
    if not principal.has(view_perm):
        raise PermissionDenied(details={"permission": view_perm})
    rows = (await session.scalars(select(model).where(scope(principal)).order_by(model.id))).all()
    columns = [c.key for c in model.__mapper__.column_attrs]
    buf = io.StringIO()
    buf.write("﻿")
    w = csv.writer(buf)
    w.writerow(columns)
    for row in rows:
        snap = snapshot(row)
        w.writerow([_cell(snap.get(c)) for c in columns])
    record(session, actor_id=principal.id, action=f"export.{entity}", meta={"rows": len(rows)})
    await session.commit()
    return StreamingResponse(
        iter([buf.getvalue()]),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{entity}.csv"'},
    )


# ------------------------------------------------------------------ Excel (admins)
XLSX_ENTITIES = ("customers", "leads", "payments", "debtors", "contracts", "tasks", "support", "team", "audit")
XLSX_MIME = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


def _may_download(principal: Principal) -> None:
    """Data leaves the system only through admins: the superadmin, or someone the superadmin granted export.data."""
    if not (principal.user.is_superadmin or principal.has("export.data")):
        raise PermissionDenied("Only admins can download data", details={"permission": "export.data"})


@router.get("/{entity}.xlsx")
async def export_xlsx(
    entity: str = Path(pattern="^(all|customers|leads|payments|debtors|contracts|tasks|support|team|audit)$"),
    principal: Principal = Depends(get_principal),
    session: AsyncSession = Depends(get_session),
):
    from datetime import date

    from app.modules.export.xlsx import build
    from app.modules.notifications.service import notify_many

    _may_download(principal)
    wanted = list(XLSX_ENTITIES) if entity == "all" else [entity]
    data, stats = await build(session, principal, wanted)
    record(session, actor_id=principal.id, action=f"export.{entity}", meta={"format": "xlsx", "rows": stats})
    if not principal.user.is_superadmin:
        # someone other than the owner took data out: the superadmins hear about it
        from app.modules.auth.models import User

        bosses = list(await session.scalars(select(User.id).where(User.is_superadmin.is_(True), User.is_active.is_(True))))
        await notify_many(session, bosses, type="security.export", title=f"{principal.user.full_name}: Excel ({entity})",
                          params={"name": principal.user.full_name, "what": entity}, entity_type="user",
                          entity_id=principal.id)
    await session.commit()
    name = f"cora-{entity}-{date.today().isoformat()}.xlsx"
    return StreamingResponse(iter([data]), media_type=XLSX_MIME,
                             headers={"Content-Disposition": f'attachment; filename="{name}"',
                                      "Cache-Control": "no-store"})
