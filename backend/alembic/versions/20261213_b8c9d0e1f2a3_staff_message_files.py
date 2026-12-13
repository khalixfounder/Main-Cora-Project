"""team chat: photos, videos, voice messages and files on a staff message

Revision ID: b8c9d0e1f2a3
Revises: a7b8c9d0e1f2
Create Date: 2026-12-13
"""
import sqlalchemy as sa
from alembic import op

revision = "b8c9d0e1f2a3"
down_revision = "a7b8c9d0e1f2"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("staff_messages", sa.Column("file_key", sa.String(32), nullable=True))


def downgrade() -> None:
    op.drop_column("staff_messages", "file_key")
