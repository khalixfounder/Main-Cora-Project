"""task outcome: what came of a finished task

Revision ID: b8c3d6e5f7a9
Revises: a7b2c5d4e6f8
Create Date: 2026-12-06
"""

import sqlalchemy as sa
from alembic import op

revision = "b8c3d6e5f7a9"
down_revision = "a7b2c5d4e6f8"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("tasks", sa.Column("result", sa.Text()))


def downgrade() -> None:
    op.drop_column("tasks", "result")
