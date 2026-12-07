"""tariffs can be deleted (kept hidden when history uses them)

Revision ID: b4c9d2e3f5a6
Revises: a3b8c1d2e4f5
"""

import sqlalchemy as sa
from alembic import op

revision = "b4c9d2e3f5a6"
down_revision = "a3b8c1d2e4f5"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("tariffs", sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True))


def downgrade() -> None:
    op.drop_column("tariffs", "deleted_at")
