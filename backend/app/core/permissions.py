"""Permission catalog (TZ section 4).

A permission is `module.action`. A role grants it with a scope:
own | team | region | all. Roles are created and edited from the UI by the
Superadmin; this file only lists what permissions exist and the default roles
created on first start.
"""

SCOPES = ("own", "team", "region", "all")

PERMISSIONS: dict[str, str] = {
    # M1 core
    "users.view": "Xodimlarni ko'rish",
    "users.manage": "Xodimlarni yaratish va tahrirlash",
    "roles.manage": "Rollar va huquqlarni boshqarish",
    "audit.view": "Audit jurnalini ko'rish",
    # M2 CRM
    "leads.view": "Lidlarni ko'rish",
    "leads.create": "Lid yaratish",
    "leads.edit": "Lidni tahrirlash",
    "leads.assign": "Lid mas'ulini almashtirish",
    "leads.convert": "Lidni mijozga aylantirish",
    "leads.delete": "Lidni arxivlash",
    "pipelines.manage": "Voronkalarni sozlash",
    "tasks.view": "Vazifalarni ko'rish",
    "tasks.manage": "Vazifa yaratish va tahrirlash",
    # M3 customers
    "customers.view": "Mijozlarni ko'rish",
    "customers.create": "Mijoz yaratish",
    "customers.edit": "Mijozni tahrirlash",
    "customers.archive": "Mijozni arxivlash",
    "payments.view": "To'lovlarni ko'rish",
    "payments.create": "To'lov kiritish",
    "payments.confirm": "To'lovni tasdiqlash yoki bekor qilish",
    "tariffs.manage": "Tariflarni boshqarish",
    # Support (Cora AI bot problem reports)
    "support.view": "Muammolarni (support) ko'rish",
    "support.manage": "Muammoni olish, yopish va topshirish",
    # Money out and people
    "expenses.view": "Xarajatlarni ko'rish",
    "expenses.manage": "Xarajat kiritish va tahrirlash",
    "hr.view": "HR: xodimlar, oyliklar va ta'tillarni ko'rish",
    "hr.manage": "HR: oylik, avans, mukofot, jarima va ta'tillarni kiritish",
    "accounts.view": "Kartalar va kassa: qoldiq va harakatlarni ko'rish",
    "accounts.manage": "Kartalar va kassa: qo'shish, tahrirlash, pul o'tkazish",
    # M10 / M11
    "reports.view": "Hisobotlarni ko'rish",
    "export.data": "Ma'lumotni eksport qilish",
    "settings.manage": "Tizim sozlamalari",
}

# Permissions whose scope actually narrows the data returned.
SCOPED_PERMISSIONS = {
    "leads.view", "leads.edit", "leads.assign", "leads.convert", "leads.delete",
    "tasks.view", "tasks.manage",
    "customers.view", "customers.edit", "customers.archive",
    "payments.view", "payments.create",
    "support.view", "support.manage",
}


def _all(scope: str = "all") -> dict[str, str]:
    return {code: scope for code in PERMISSIONS}


# TZ 4: default roles; open question 2 (team composition) is still unanswered,
# so these are a starting point the Superadmin edits in the UI.
DEFAULT_ROLES: dict[str, dict] = {
    # Every admin works with what is assigned to them; the Superadmin sees everything.
    "admin": {
        "name": "Admin",
        "permissions": {
            "leads.view": "own", "leads.create": "all", "leads.edit": "own", "leads.convert": "own",
            "tasks.view": "own", "tasks.manage": "own",
            "customers.view": "own", "customers.create": "all", "customers.edit": "own",
            "payments.view": "own", "payments.create": "own",
            "support.view": "own", "support.manage": "own",
            "users.view": "all",
        },
    },
    "manager": {
        "name": "Руководитель",
        "permissions": {
            **{c: "all" for c in PERMISSIONS if c not in ("roles.manage", "settings.manage", "export.data")},
        },
    },
    "sales": {
        "name": "Менеджер продаж",
        "permissions": {
            "leads.view": "own", "leads.create": "all", "leads.edit": "own",
            "leads.convert": "own", "tasks.view": "own", "tasks.manage": "own",
            "customers.view": "own", "customers.create": "all", "customers.edit": "own",
            "payments.view": "own", "payments.create": "own", "users.view": "all",
        },
    },
    "call_operator": {
        "name": "Колл-оператор",
        "permissions": {
            "leads.view": "own", "leads.create": "all", "leads.edit": "own",
            "tasks.view": "own", "tasks.manage": "own", "users.view": "all",
        },
    },
    "support": {
        "name": "Поддержка",
        "permissions": {
            "customers.view": "all", "payments.view": "all", "leads.view": "all",
            "tasks.view": "own", "tasks.manage": "own", "users.view": "all",
            "support.view": "all", "support.manage": "all",
        },
    },
    "finance": {
        "name": "Финансист / кассир",
        "permissions": {
            "customers.view": "all", "payments.view": "all", "payments.create": "all",
            "payments.confirm": "all", "tariffs.manage": "all", "reports.view": "all",
            "users.view": "all", "expenses.view": "all", "expenses.manage": "all", "hr.view": "all",
            "accounts.view": "all", "accounts.manage": "all",
        },
    },
    "viewer": {
        "name": "Наблюдатель",
        "permissions": {"reports.view": "all"},
    },
}
