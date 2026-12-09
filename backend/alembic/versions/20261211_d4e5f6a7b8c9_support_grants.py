"""the support role and the manager get the support tickets they were meant to have

The tickets came after the roles were seeded, and seeding never touches an existing role,
so "support" could not open a single ticket and "manager" could not see them either.
A role that already has the permission (or was edited to another scope) is left alone.

Revision ID: d4e5f6a7b8c9
Revises: c3d4e5f6a7b8
"""

import sqlalchemy as sa
from alembic import op

revision = "d4e5f6a7b8c9"
down_revision = "c3d4e5f6a7b8"
branch_labels = None
depends_on = None

GRANTS = {"support": ("support.view", "support.manage"), "manager": ("support.view", "support.manage")}


def upgrade() -> None:
    conn = op.get_bind()
    for role, codes in GRANTS.items():
        for code in codes:
            conn.execute(sa.text(
                "insert into role_permissions (role_id, permission_code, scope, conditions) "
                "select id, cast(:p as varchar), 'all', '{}'::jsonb from roles where code = cast(:r as varchar) "
                "and exists (select 1 from permissions where code = cast(:p as varchar)) "
                "and not exists (select 1 from role_permissions rp where rp.role_id = roles.id "
                "and rp.permission_code = cast(:p as varchar))"),
                {"p": code, "r": role})


def downgrade() -> None:
    pass  # granting back what was always meant is not undone
