"""audit journal append-only

Revision ID: a3b8c1d2e4f5
Revises: f2a7b0c9d1e3
"""

from alembic import op

revision = "a3b8c1d2e4f5"
down_revision = "f2a7b0c9d1e3"
branch_labels = None
depends_on = None

from app.modules.audit.immutable import CREATE, DROP  # noqa: E402  (one copy of the SQL, also used by tests)


def upgrade() -> None:
    for sql in CREATE:
        op.execute(sql)


def downgrade() -> None:
    for sql in DROP:
        op.execute(sql)
