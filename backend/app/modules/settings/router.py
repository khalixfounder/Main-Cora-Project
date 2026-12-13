from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.approval import owner_ok
from app.core.db import get_session
from app.core.deps import Principal, get_principal, require
from app.core.errors import BusinessRuleError, NotFound
from app.modules.audit.service import record
from app.modules.settings import service
from app.modules.settings.models import SystemSetting

router = APIRouter(prefix="/settings", tags=["settings"])


class SettingIn(BaseModel):
    value: object


@router.get("")
async def read_settings(
    _: Principal = Depends(get_principal), session: AsyncSession = Depends(get_session)
) -> dict:
    """Every signed-in user reads settings (regions, products, sources for forms)."""
    return await service.get_all(session)


@router.get("/schema")
async def settings_schema(_: Principal = Depends(get_principal)) -> list[dict]:
    return [
        {"key": k, "default": d, "type": t.__name__, "description": desc}
        for k, (d, t, desc) in service.DEFINITIONS.items()
    ]


SECURITY_KEYS = {"twofa_mode", "lockout_attempts", "lockout_minutes", "password_min_length", "session_idle_days",
                 "google_client_id"}


@router.put("/{key}")
async def write_setting(
    key: str,
    data: SettingIn,
    principal: Principal = Depends(require("settings.manage")),
    session: AsyncSession = Depends(get_session),
    _ok: None = Depends(owner_ok("settings.update")),
) -> dict:
    if key not in service.DEFINITIONS:
        raise NotFound("Unknown setting", code="unknown_setting")
    try:
        value = service.coerce(key, data.value)
    except ValueError as exc:
        raise BusinessRuleError(str(exc), code="invalid_setting") from exc
    if key == "twofa_mode" and value != "off" and not principal.user.tg_id:
        # turning the code on without a Telegram of one's own would lock the admin out of their own settings
        raise BusinessRuleError("Link your own Telegram first", code="telegram_required")
    old = await service.get_value(session, key)
    row = await session.get(SystemSetting, key)
    if row is None:
        row = SystemSetting(key=key, value=value, updated_by_id=principal.id)
        session.add(row)
    else:
        row.value = value
        row.updated_by_id = principal.id
    record(
        session,
        actor_id=principal.id,
        action="setting.update",
        entity_type="system_settings",
        entity_id=key,
        before={"value": old},
        after={"value": value},
    )
    if key in SECURITY_KEYS and old != value:
        from app.modules.auth import security as sec

        await sec.alert_superadmins(
            session, type="security.setting", exclude=principal.id, entity_type=None,
            title="Изменена настройка безопасности", body=f"{principal.user.full_name}: {key} {old} → {value}",
            params={"actor": principal.user.full_name, "key": key, "old": str(old), "new": str(value)})
    await session.commit()
    return {"key": key, "value": value}
