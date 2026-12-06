"""notification params, Tajikistan defaults

Revision ID: b7e2a4c91d30
Revises: 9c1f8ed45533
Create Date: 2026-12-06
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "b7e2a4c91d30"
down_revision = "9c1f8ed45533"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("notifications", sa.Column("params", postgresql.JSONB(), nullable=True))
    # Cora works in Tajikistan: tariffs that were never priced move to somoni.
    op.execute("UPDATE tariffs SET currency = 'TJS' WHERE currency = 'UZS' AND price = 0")


def downgrade() -> None:
    op.drop_column("notifications", "params")
