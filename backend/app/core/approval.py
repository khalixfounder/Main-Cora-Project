"""Dependency for every change that needs the owner: `Depends(owner_ok("payment.create"))`.

Put it after the permission dependency, so someone without the right gets 403, not a request.
- the owner (superadmin): his own password, every time;
- the replay of a request he approved: let through once;
- anyone else: the change is kept as an approval request and the call stops with 409 approval_pending.
"""
import json

from fastapi import Depends, Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.confirm import password_confirmed
from app.core.db import get_session
from app.core.deps import Principal, get_principal
from app.core.errors import AppError


class ApprovalPending(AppError):
    status_code = 409
    code = "approval_pending"


def owner_ok(action: str):
    async def dependency(request: Request, principal: Principal = Depends(get_principal),
                         session: AsyncSession = Depends(get_session)) -> None:
        from app.modules.approvals import service

        header = request.headers.get(service.EXEC_HEADER)
        if header:
            await service.consume(request, principal, header)
            return
        if "json" not in request.headers.get("content-type", "json"):
            raise RuntimeError(f"{action}: only JSON requests can wait for the owner")
        raw = (await request.body()).decode("utf-8", "replace")
        try:
            data = json.loads(raw) if raw else {}
        except ValueError:
            data = {}
        if not isinstance(data, dict):
            data = {}
        if not await service.needs_approval(session, action, principal, data):
            return
        if principal.user.is_superadmin:
            await password_confirmed(request, principal, session)
            return
        ar = await service.open_request(session, principal.user, action, request.method, request.url.path,
                                        request.url.query or None, data, raw=raw if action != "payment.create" else None)
        await session.commit()
        raise ApprovalPending("Sent to the owner for approval", details={"id": ar.id, "action": action})

    return dependency
