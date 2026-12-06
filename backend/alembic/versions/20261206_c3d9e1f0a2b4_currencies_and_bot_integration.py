"""multi-currency prices, customer currency, Cora bot integration

Revision ID: c3d9e1f0a2b4
Revises: b7e2a4c91d30
Create Date: 2026-12-06
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "c3d9e1f0a2b4"
down_revision = "b7e2a4c91d30"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("tariffs", sa.Column("prices", postgresql.JSONB(), nullable=False, server_default="{}"))
    op.add_column("customers", sa.Column("currency", sa.String(3), nullable=False, server_default="TJS"))
    # Existing customers keep the currency of their tariff.
    op.execute("UPDATE customers c SET currency = t.currency FROM tariffs t WHERE t.id = c.tariff_id")

    op.add_column("leads", sa.Column("external_source", sa.String(32), nullable=True))
    op.add_column("leads", sa.Column("external_id", sa.String(64), nullable=True))
    op.create_unique_constraint("uq_leads_external", "leads", ["external_source", "external_id"])

    op.create_table(
        "integration_events",
        sa.Column("id", sa.BigInteger(), primary_key=True),
        sa.Column("source", sa.String(32), nullable=False),
        sa.Column("idempotency_key", sa.String(200), nullable=False, unique=True),
        sa.Column("event", sa.String(64), nullable=False),
        sa.Column("payload", postgresql.JSONB(), nullable=False),
        sa.Column("lead_id", sa.BigInteger(), sa.ForeignKey("leads.id", ondelete="SET NULL"), nullable=True),
        sa.Column("received_at", sa.DateTime(timezone=True), nullable=False),
    )


def downgrade() -> None:
    op.drop_table("integration_events")
    op.drop_constraint("uq_leads_external", "leads", type_="unique")
    op.drop_column("leads", "external_id")
    op.drop_column("leads", "external_source")
    op.drop_column("customers", "currency")
    op.drop_column("tariffs", "prices")
