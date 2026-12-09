"""company cards, cash desks and bank accounts; payments and expenses are booked to one

Revision ID: a1b2c3d4e5f6
Revises: f8a3b6c7d9e0
"""

import sqlalchemy as sa
from alembic import op

revision = "a1b2c3d4e5f6"
down_revision = "f8a3b6c7d9e0"
branch_labels = None
depends_on = None

PERMS = {
    "accounts.view": "Kartalar va kassa: qoldiq va harakatlarni ko'rish",
    "accounts.manage": "Kartalar va kassa: qo'shish, tahrirlash, pul o'tkazish",
}
GRANTS = {"manager": list(PERMS), "finance": list(PERMS)}


def upgrade() -> None:
    op.create_table(
        "payment_accounts",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("name", sa.String(80), nullable=False),
        sa.Column("kind", sa.String(16), nullable=False, server_default="card"),
        sa.Column("card_number", sa.String(32)),
        sa.Column("holder", sa.String(120)),
        sa.Column("bank", sa.String(80)),
        sa.Column("currency", sa.String(3), nullable=False, server_default="TJS"),
        sa.Column("opening_balance", sa.Numeric(14, 2), nullable=False, server_default="0"),
        sa.Column("color", sa.String(16)),
        sa.Column("is_primary", sa.Boolean, nullable=False, server_default="false"),
        sa.Column("is_active", sa.Boolean, nullable=False, server_default="true"),
        sa.Column("position", sa.Integer, nullable=False, server_default="0"),
        sa.Column("note", sa.Text),
        sa.Column("created_by_id", sa.Integer, sa.ForeignKey("users.id", ondelete="SET NULL")),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_table(
        "account_transfers",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("from_account_id", sa.Integer, sa.ForeignKey("payment_accounts.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("to_account_id", sa.Integer, sa.ForeignKey("payment_accounts.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("amount", sa.Numeric(14, 2), nullable=False),
        sa.Column("currency", sa.String(3), nullable=False),
        sa.Column("moved_on", sa.Date, nullable=False),
        sa.Column("note", sa.Text),
        sa.Column("created_by_id", sa.Integer, sa.ForeignKey("users.id", ondelete="SET NULL")),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    for table in ("payments", "expenses"):
        op.add_column(table, sa.Column("account_id", sa.Integer, sa.ForeignKey("payment_accounts.id", ondelete="SET NULL")))
        op.create_index(f"ix_{table}_account_id", table, ["account_id"])
    conn = op.get_bind()
    for code, desc in PERMS.items():
        conn.execute(sa.text(
            "insert into permissions (code, module, description) values (cast(:c as varchar), cast(:m as varchar), "
            "cast(:d as varchar)) on conflict (code) do nothing"),
            {"c": code, "m": "accounts", "d": desc})
    for role, codes in GRANTS.items():
        for code in codes:
            conn.execute(sa.text(
                "insert into role_permissions (role_id, permission_code, scope, conditions) "
                "select id, cast(:p as varchar), 'all', '{}'::jsonb from roles where code = cast(:r as varchar) "
                "and not exists (select 1 from role_permissions rp where rp.role_id = roles.id "
                "and rp.permission_code = cast(:p as varchar))"),
                {"p": code, "r": role})


def downgrade() -> None:
    op.execute("delete from role_permissions where permission_code in ('accounts.view','accounts.manage')")
    op.execute("delete from permissions where code in ('accounts.view','accounts.manage')")
    for table in ("payments", "expenses"):
        op.drop_index(f"ix_{table}_account_id", table)
        op.drop_column(table, "account_id")
    op.drop_table("account_transfers")
    op.drop_table("payment_accounts")
