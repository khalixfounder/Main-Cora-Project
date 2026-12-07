"""tariff bonus months: pay N months, use N + bonus

Revision ID: c5d0e3f4a6b7
Revises: b4c9d2e3f5a6
"""

import sqlalchemy as sa
from alembic import op

revision = "c5d0e3f4a6b7"
down_revision = "b4c9d2e3f5a6"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("tariffs", sa.Column("bonus_months", sa.Integer(), nullable=False, server_default="0"))
    op.add_column("payments", sa.Column("bonus_months", sa.Integer(), nullable=False, server_default="0"))
    op.add_column("subscriptions", sa.Column("bonus_months", sa.Integer(), nullable=False, server_default="0"))


def downgrade() -> None:
    op.drop_column("subscriptions", "bonus_months")
    op.drop_column("payments", "bonus_months")
    op.drop_column("tariffs", "bonus_months")
