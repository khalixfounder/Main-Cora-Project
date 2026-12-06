"""who wrote each operator line in bot chats; faster chat lists

Revision ID: a7b2c5d4e6f8
Revises: f6a1b4c3d5e7
Create Date: 2026-12-06
"""

import sqlalchemy as sa
from alembic import op

revision = "a7b2c5d4e6f8"
down_revision = "f6a1b4c3d5e7"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("bot_messages", sa.Column("author", sa.String(120)))
    op.create_index("ix_bot_messages_conv_sent", "bot_messages", ["conversation_id", "sent_at"])
    op.create_index("ix_leads_external", "leads", ["external_source", "external_id"])


def downgrade() -> None:
    op.drop_index("ix_leads_external", table_name="leads")
    op.drop_index("ix_bot_messages_conv_sent", table_name="bot_messages")
    op.drop_column("bot_messages", "author")
