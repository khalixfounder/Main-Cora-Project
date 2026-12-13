"""System settings (M11): rule parameters live here, not in code (TZ 1.3, 4)."""

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.settings.models import SystemSetting

# key -> (default, type, description)
DEFINITIONS: dict[str, tuple[object, type, str]] = {
    "trial_days": (14, int, "Tekin sinov muddati, kun"),
    "payment_reminder_days": (3, int, "To'lov muddatiga necha kun qolganda eslatiladi"),
    "attach_days": (90, int, "Mijozni hamkorga biriktirish muddati, kun (M4)"),
    "default_currency": ("TJS", str, "Asosiy valyuta"),
    "bot_responsible_id": (0, int, "Bot lidlari uchun mas'ul xodim (0 = birinchi superadmin)"),
    "bot_notify_customer": (True, bool, "Lid bosqichi yoki muammo holati o'zgarsa, mijozga botda xabar yuborish"),
    "currencies": (["TJS", "UZS", "USD"], list, "To'lov valyutalari"),
    "users_included": (3, int, "Tarif narxiga kiradigan xodimlar (foydalanuvchilar) soni"),
    "extra_user_prices": ({}, dict, "Har bir qo'shimcha xodim uchun oylik narx, valyuta bo'yicha; bo'sh — tarif narxidan ulush"),
    "approval_customers": (True, bool, "Xodim mijoz ma'lumotini o'zgartirsa ham egadan ruxsat so'raladi"),
    "partners_enabled": (False, bool, "Hamkorlar moduli (M4) yoqilganmi"),
    "amo_sync_mode": ("off", str, "amoCRM rejimi: off | import | sync"),
    "twofa_mode": ("off", str, "Telegram kodi bilan kirish: off | admins | all"),
    "lockout_attempts": (5, int, "Nechta noto'g'ri paroldan keyin vaqtincha bloklanadi"),
    "lockout_minutes": (15, int, "Bloklash muddati, daqiqa"),
    "password_min_length": (10, int, "Parolning eng kam uzunligi"),
    "google_client_id": ("", str, "Google bilan kirish: OAuth Client ID (bo'sh — o'chiq)"),
    "session_idle_days": (14, int, "Shuncha kun ishlatilmagan sessiya avtomatik yopiladi"),
    "regions": (
        [
            "Душанбе", "Согдийская область", "Хатлонская область",
            "Районы республиканского подчинения", "ГБАО",
        ],
        list,
        "Viloyatlar ro'yxati",
    ),
    "products": (["ERP", "POS", "CRM", "Production", "Distribution", "Logistics", "Warehouse", "HR"], list, "Mahsulotlar"),
    "lead_sources": (
        ["manual", "call", "instagram", "telegram", "import", "website", "referral"],
        list,
        "Lid manbalari",
    ),
}

ENUM_VALUES = {"amo_sync_mode": {"off", "import", "sync"}, "twofa_mode": {"off", "admins", "all"}}


def coerce(key: str, value):
    if key not in DEFINITIONS:
        raise KeyError(key)
    _, typ, _ = DEFINITIONS[key]
    if typ is bool:
        if not isinstance(value, bool):
            raise ValueError("expected boolean")
    elif typ is int:
        if isinstance(value, bool) or not isinstance(value, int) or value < 0:
            raise ValueError("expected non-negative integer")
    elif typ is list:
        if not isinstance(value, list) or not all(isinstance(v, str) for v in value):
            raise ValueError("expected list of strings")
    elif typ is str:
        if not isinstance(value, str):
            raise ValueError("expected string")
    elif typ is dict:
        # currency -> monthly amount; empty values are dropped
        if not isinstance(value, dict):
            raise ValueError("expected object")
        clean = {}
        for cur, amount in value.items():
            if amount in (None, ""):
                continue
            if not isinstance(cur, str) or len(cur) != 3:
                raise ValueError("expected currency codes")
            try:
                n = float(str(amount))
            except ValueError:
                raise ValueError("expected numbers") from None
            if n < 0 or n > 1e12:
                raise ValueError("expected a non-negative amount")
            clean[cur.upper()] = str(amount)
        value = clean
    allowed = ENUM_VALUES.get(key)
    if allowed and value not in allowed:
        raise ValueError(f"expected one of {sorted(allowed)}")
    return value


async def get_all(session: AsyncSession) -> dict:
    values = {key: default for key, (default, _, _) in DEFINITIONS.items()}
    for row in await session.scalars(select(SystemSetting)):
        if row.key in values:
            values[row.key] = row.value
    return values


async def get_value(session: AsyncSession, key: str):
    row = await session.get(SystemSetting, key)
    return row.value if row is not None else DEFINITIONS[key][0]
