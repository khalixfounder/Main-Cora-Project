"""how many staff accounts a customer has: the plan covers a few, each one above costs extra

Revision ID: e5f6a7b8c9d0
Revises: d4e5f6a7b8c9
"""

import sqlalchemy as sa
from alembic import op

revision = "e5f6a7b8c9d0"
down_revision = "d4e5f6a7b8c9"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("customers", sa.Column("users_count", sa.Integer))


def downgrade() -> None:
    op.drop_column("customers", "users_count")
