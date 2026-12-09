"""transactions of Payme and Click, as their merchant APIs report them

Revision ID: c3d4e5f6a7b8
Revises: b2c3d4e5f6a7
"""

import sqlalchemy as sa
from alembic import op

revision = "c3d4e5f6a7b8"
down_revision = "b2c3d4e5f6a7"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "gateway_transactions",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("provider", sa.String(16), nullable=False),
        sa.Column("ext_id", sa.String(64), nullable=False),
        sa.Column("payment_id", sa.Integer, sa.ForeignKey("payments.id", ondelete="SET NULL"), index=True),
        sa.Column("amount", sa.BigInteger, nullable=False),  # tiyin
        sa.Column("state", sa.Integer, nullable=False),  # 1 created, 2 performed, -1 cancelled, -2 cancelled after
        sa.Column("reason", sa.Integer),
        sa.Column("ext_time", sa.BigInteger),  # the gateway's own time, ms
        sa.Column("create_time", sa.BigInteger, nullable=False),  # ms
        sa.Column("perform_time", sa.BigInteger, nullable=False, server_default="0"),
        sa.Column("cancel_time", sa.BigInteger, nullable=False, server_default="0"),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint("provider", "ext_id", name="uq_gateway_transactions_provider_ext_id"),
    )


def downgrade() -> None:
    op.drop_table("gateway_transactions")
