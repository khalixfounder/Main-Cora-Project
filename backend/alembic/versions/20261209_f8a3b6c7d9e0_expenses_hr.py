"""expenses (TJS / UZS / USD, by category) and HR: employees, payroll, absences

Revision ID: f8a3b6c7d9e0
Revises: e7f2a5b6c8d9
"""

import sqlalchemy as sa
from alembic import op

revision = "f8a3b6c7d9e0"
down_revision = "e7f2a5b6c8d9"
branch_labels = None
depends_on = None

TS = (sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
      sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False))

CATEGORIES = [
    ("payroll", "Oylik va avanslar", "#5b3fd6"),
    (None, "Ijara", "#1d6fd1"),
    (None, "Kommunal xizmatlar", "#0891b2"),
    (None, "Internet va aloqa", "#0ea5e9"),
    (None, "Reklama va marketing", "#db2777"),
    (None, "Transport va yoqilg'i", "#ea580c"),
    (None, "Ofis va xo'jalik", "#65a30d"),
    (None, "Uskunalar", "#7c3aed"),
    (None, "Soliq va to'lovlar", "#dc2626"),
    (None, "Boshqa", "#64748b"),
]
NEW_PERMISSIONS = {
    "expenses.view": "Xarajatlarni ko'rish",
    "expenses.manage": "Xarajat kiritish va tahrirlash",
    "hr.view": "HR: xodimlar, oyliklar va ta'tillarni ko'rish",
    "hr.manage": "HR: oylik, avans, mukofot, jarima va ta'tillarni kiritish",
}
# Existing seeded roles get the new rights the fresh defaults would give them.
GRANTS = {
    "manager": ["expenses.view", "expenses.manage", "hr.view", "hr.manage"],
    "finance": ["expenses.view", "expenses.manage", "hr.view"],
}


def upgrade() -> None:
    op.create_table(
        "hr_employees",
        sa.Column("id", sa.BigInteger(), primary_key=True),
        sa.Column("full_name", sa.String(200), nullable=False),
        sa.Column("user_id", sa.BigInteger(), sa.ForeignKey("users.id", ondelete="SET NULL"), unique=True),
        sa.Column("phone", sa.String(32)),
        sa.Column("position", sa.String(120)),
        sa.Column("department", sa.String(120)),
        sa.Column("employment", sa.String(16), nullable=False, server_default="full"),
        sa.Column("status", sa.String(16), nullable=False, server_default="working"),
        sa.Column("hired_on", sa.Date()),
        sa.Column("left_on", sa.Date()),
        sa.Column("birth_date", sa.Date()),
        sa.Column("salary", sa.Numeric(14, 2), nullable=False, server_default="0"),
        sa.Column("currency", sa.String(3), nullable=False, server_default="TJS"),
        sa.Column("pay_day", sa.Integer()),
        sa.Column("passport", sa.String(64)),
        sa.Column("tax_id", sa.String(32)),
        sa.Column("card", sa.String(32)),
        sa.Column("address", sa.String(300)),
        sa.Column("emergency_contact", sa.String(200)),
        sa.Column("notes", sa.Text()),
        sa.Column("created_by_id", sa.BigInteger(), sa.ForeignKey("users.id", ondelete="SET NULL")),
        *[c.copy() for c in TS],
    )
    op.create_table(
        "payroll_entries",
        sa.Column("id", sa.BigInteger(), primary_key=True),
        sa.Column("employee_id", sa.BigInteger(), sa.ForeignKey("hr_employees.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("period", sa.String(7), nullable=False),
        sa.Column("kind", sa.String(16), nullable=False),
        sa.Column("amount", sa.Numeric(14, 2), nullable=False),
        sa.Column("currency", sa.String(3), nullable=False),
        sa.Column("paid_on", sa.Date(), nullable=False),
        sa.Column("method", sa.String(16), nullable=False, server_default="cash"),
        sa.Column("note", sa.Text()),
        sa.Column("created_by_id", sa.BigInteger(), sa.ForeignKey("users.id", ondelete="SET NULL")),
        *[c.copy() for c in TS],
    )
    op.create_index("ix_payroll_period", "payroll_entries", ["period", "employee_id"])
    op.create_table(
        "hr_absences",
        sa.Column("id", sa.BigInteger(), primary_key=True),
        sa.Column("employee_id", sa.BigInteger(), sa.ForeignKey("hr_employees.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("kind", sa.String(16), nullable=False),
        sa.Column("starts_on", sa.Date(), nullable=False),
        sa.Column("ends_on", sa.Date(), nullable=False),
        sa.Column("note", sa.Text()),
        sa.Column("created_by_id", sa.BigInteger(), sa.ForeignKey("users.id", ondelete="SET NULL")),
        *[c.copy() for c in TS],
    )
    cats = op.create_table(
        "expense_categories",
        sa.Column("id", sa.BigInteger(), primary_key=True),
        sa.Column("name", sa.String(80), nullable=False),
        sa.Column("code", sa.String(32), unique=True),
        sa.Column("color", sa.String(16)),
        sa.Column("position", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
        *[c.copy() for c in TS],
    )
    op.create_table(
        "expenses",
        sa.Column("id", sa.BigInteger(), primary_key=True),
        sa.Column("spent_on", sa.Date(), nullable=False),
        sa.Column("category_id", sa.BigInteger(), sa.ForeignKey("expense_categories.id", ondelete="SET NULL"), index=True),
        sa.Column("amount", sa.Numeric(14, 2), nullable=False),
        sa.Column("currency", sa.String(3), nullable=False, server_default="TJS"),
        sa.Column("method", sa.String(16), nullable=False, server_default="cash"),
        sa.Column("payee", sa.String(200)),
        sa.Column("note", sa.Text()),
        sa.Column("receipt_key", sa.String(32)),
        sa.Column("payroll_entry_id", sa.BigInteger(), sa.ForeignKey("payroll_entries.id", ondelete="CASCADE"), unique=True),
        sa.Column("created_by_id", sa.BigInteger(), sa.ForeignKey("users.id", ondelete="SET NULL")),
        sa.Column("deleted_at", sa.DateTime(timezone=True)),
        *[c.copy() for c in TS],
    )
    op.create_index("ix_expenses_spent", "expenses", ["spent_on", "currency"])

    now = sa.text("now()")
    conn = op.get_bind()
    for i, (code, name, color) in enumerate(CATEGORIES):
        conn.execute(sa.insert(cats).values(name=name, code=code, color=color, position=i, is_active=True,
                                            created_at=now, updated_at=now))
    for code, desc in NEW_PERMISSIONS.items():
        conn.execute(sa.text(
            "insert into permissions (code, module, description) values (cast(:c as varchar), cast(:m as varchar), "
            "cast(:d as varchar)) on conflict (code) do nothing"),
            {"c": code, "m": code.split(".")[0], "d": desc})
    for role, codes in GRANTS.items():
        for code in codes:
            conn.execute(sa.text(
                "insert into role_permissions (role_id, permission_code, scope, conditions) "
                "select id, cast(:p as varchar), 'all', '{}'::jsonb from roles where code = cast(:r as varchar) "
                "and not exists (select 1 from role_permissions rp where rp.role_id = roles.id "
                "and rp.permission_code = cast(:p as varchar))"),
                {"p": code, "r": role})


def downgrade() -> None:
    op.execute("delete from role_permissions where permission_code in "
               "('expenses.view','expenses.manage','hr.view','hr.manage')")
    op.execute("delete from permissions where code in ('expenses.view','expenses.manage','hr.view','hr.manage')")
    op.drop_table("expenses")
    op.drop_table("expense_categories")
    op.drop_table("hr_absences")
    op.drop_table("payroll_entries")
    op.drop_table("hr_employees")
