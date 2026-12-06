"""password reset by a Telegram code

Revision ID: e1f6a9b8c0d2
Revises: d0e5f8a7b9c1
"""
import sqlalchemy as sa
from alembic import op

revision = "e1f6a9b8c0d2"
down_revision = "d0e5f8a7b9c1"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("login_challenges", sa.Column("purpose", sa.String(16), nullable=False, server_default="login"))
    op.add_column("login_challenges", sa.Column("verified_at", sa.DateTime(timezone=True)))


def downgrade() -> None:
    op.drop_column("login_challenges", "verified_at")
    op.drop_column("login_challenges", "purpose")
