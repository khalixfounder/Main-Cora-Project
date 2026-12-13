"""hr: profit_percent — a share of the company's monthly profit on top of the salary

Revision ID: a7b8c9d0e1f2
Revises: f6a7b8c9d0e1
Create Date: 2026-12-13
"""
import sqlalchemy as sa
from alembic import op

revision = "a7b8c9d0e1f2"
down_revision = "f6a7b8c9d0e1"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("hr_employees", sa.Column("profit_percent", sa.Numeric(5, 2), nullable=False, server_default="0"))


def downgrade() -> None:
    op.drop_column("hr_employees", "profit_percent")
