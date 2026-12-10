from fastapi import APIRouter, Depends, File, Query, UploadFile
from pydantic import BaseModel
from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.confirm import password_confirmed
from app.core.db import get_session, utcnow
from app.core.deps import Principal, get_principal
from app.core.errors import BusinessRuleError, NotFound, PermissionDenied
from app.modules.approvals import service
from app.modules.approvals.models import ApprovalRequest
from app.modules.auth.models import User

router = APIRouter(prefix="/approvals", tags=["approvals"])

MAX_RECEIPT = 10 * 1024 * 1024


class ApprovalOut(BaseModel):
    id: int
    action: str
    group: str
    status: str
    summary: dict
    requester_id: int
    requester_name: str | None
    approver_name: str | None
    has_receipt: bool
    error: str | None
    result_id: int | None
    created_at: str
    decided_at: str | None


def _expired(ar: ApprovalRequest) -> bool:
    return ar.status == "pending" and ar.created_at < utcnow() - service.TTL


async def _out(session: AsyncSession, rows: list[ApprovalRequest]) -> list[dict]:
    ids = {r.requester_id for r in rows} | {r.approver_id for r in rows if r.approver_id}
    names = dict((await session.execute(select(User.id, User.full_name).where(User.id.in_(ids)))).all()) if ids else {}
    return [{
        "id": r.id, "action": r.action, "group": service.ACTIONS.get(r.action, "money"),
        "status": "expired" if _expired(r) else r.status, "summary": r.summary or {},
        "requester_id": r.requester_id, "requester_name": names.get(r.requester_id),
        "approver_name": names.get(r.approver_id) if r.approver_id else None, "has_receipt": bool(r.file_key),
        "error": r.error, "result_id": r.result_id, "created_at": r.created_at.isoformat(),
        "decided_at": r.decided_at.isoformat() if r.decided_at else None,
    } for r in rows]


def _mine(principal: Principal):
    """The owner sees every request; anyone else only their own."""
    return None if principal.user.is_superadmin else ApprovalRequest.requester_id == principal.id


@router.get("", response_model=list[ApprovalOut])
async def list_approvals(status: str = Query("pending", pattern="^(pending|done|all)$"), limit: int = Query(100, le=300),
                         principal: Principal = Depends(get_principal), session: AsyncSession = Depends(get_session)):
    q = select(ApprovalRequest).order_by(ApprovalRequest.id.desc()).limit(limit)
    if (mine := _mine(principal)) is not None:
        q = q.where(mine)
    if status == "pending":
        q = q.where(ApprovalRequest.status == "pending", ApprovalRequest.created_at >= utcnow() - service.TTL)
    elif status == "done":
        q = q.where(or_(ApprovalRequest.status != "pending", ApprovalRequest.created_at < utcnow() - service.TTL))
    return await _out(session, list((await session.scalars(q)).all()))


@router.get("/count")
async def count_pending(principal: Principal = Depends(get_principal), session: AsyncSession = Depends(get_session)) -> dict:
    q = select(func.count()).select_from(ApprovalRequest).where(
        ApprovalRequest.status == "pending", ApprovalRequest.created_at >= utcnow() - service.TTL)
    if (mine := _mine(principal)) is not None:
        q = q.where(mine)
    return {"pending": await session.scalar(q) or 0, "owner": principal.user.is_superadmin}


@router.post("/{ar_id}/approve", response_model=ApprovalOut)
async def approve(ar_id: int, principal: Principal = Depends(get_principal), session: AsyncSession = Depends(get_session),
                  _pw: None = Depends(password_confirmed)):
    """The owner says yes (with his password): the change is made now, as he approved it."""
    ar = await service.decide(session, ar_id, principal.user, True)
    return (await _out(session, [ar]))[0]


@router.post("/{ar_id}/reject", response_model=ApprovalOut)
async def reject(ar_id: int, principal: Principal = Depends(get_principal), session: AsyncSession = Depends(get_session)):
    ar = await service.decide(session, ar_id, principal.user, False)
    return (await _out(session, [ar]))[0]


@router.post("/{ar_id}/cancel", response_model=ApprovalOut)
async def cancel(ar_id: int, principal: Principal = Depends(get_principal), session: AsyncSession = Depends(get_session)):
    """The one who asked takes it back while it still waits."""
    ar = await service.get_locked(session, ar_id)
    if ar.requester_id != principal.id:
        raise NotFound("Request not found", code="not_found")
    if ar.status != "pending":
        await session.commit()
        raise BusinessRuleError("Already decided", code="approval_decided", details={"status": ar.status})
    ar.status, ar.decided_at = "cancelled", utcnow()
    await session.commit()
    return (await _out(session, [ar]))[0]


@router.put("/{ar_id}/receipt", response_model=ApprovalOut)
async def attach_receipt(ar_id: int, file: UploadFile = File(...), principal: Principal = Depends(get_principal),
                         session: AsyncSession = Depends(get_session)):
    """The receipt of a payment or an expense that waits for the owner; it goes onto the entry once it is made."""
    from app.modules.chats.avatars import image_mime
    from app.modules.integrations import files

    ar = await service.get_locked(session, ar_id)
    if ar.requester_id != principal.id:
        raise PermissionDenied("Not yours", code="not_found")
    if ar.status != "pending" or ar.action not in ("payment.create", "expense.create"):
        raise BusinessRuleError("Cannot attach here", code="approval_decided", details={"status": ar.status})
    data = await file.read(MAX_RECEIPT + 1)
    if len(data) > MAX_RECEIPT:
        raise files.FileTooLarge("The file is larger than 10 MB")
    mime = image_mime(data) or ("application/pdf" if data[:5] == b"%PDF-" else None)
    if mime is None:
        raise BusinessRuleError("Send a photo (JPG, PNG, WebP) or a PDF", code="bad_receipt")
    stored = await files.save(session, data, conversation_id=f"approval:{ar.id}",
                              kind="photo" if mime.startswith("image/") else "document", mime=mime,
                              name=file.filename or "receipt", direction="receipt", created_by_id=principal.id)
    ar.file_key = stored.key
    await session.commit()
    return (await _out(session, [ar]))[0]
