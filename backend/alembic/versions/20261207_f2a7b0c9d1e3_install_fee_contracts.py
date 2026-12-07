"""installation fee, payment kind, customer contracts; export only for admins

Revision ID: f2a7b0c9d1e3
Revises: e1f6a9b8c0d2
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "f2a7b0c9d1e3"
down_revision = "e1f6a9b8c0d2"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("customers", sa.Column("install_fee", sa.Numeric(14, 2)))
    op.add_column("customers", sa.Column("install_fee_currency", sa.String(3)))
    op.add_column("payments", sa.Column("kind", sa.String(16), nullable=False, server_default="subscription"))
    op.create_index("ix_payments_kind", "payments", ["kind"])
    op.create_table(
        "customer_contracts",
        sa.Column("id", sa.BigInteger(), primary_key=True),
        sa.Column("customer_id", sa.BigInteger(), sa.ForeignKey("customers.id", ondelete="CASCADE"), nullable=False),
        sa.Column("number", sa.String(64)),
        sa.Column("signed_at", sa.DateTime(timezone=True)),
        sa.Column("amount", sa.Numeric(14, 2)),
        sa.Column("currency", sa.String(3)),
        sa.Column("services", postgresql.JSONB(), nullable=False, server_default="[]"),
        sa.Column("notes", sa.Text()),
        sa.Column("file_name", sa.String(200)),
        sa.Column("file_path", sa.String(300)),
        sa.Column("file_size", sa.Integer()),
        sa.Column("file_mime", sa.String(100)),
        sa.Column("created_by_id", sa.BigInteger(), sa.ForeignKey("users.id", ondelete="SET NULL")),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )
    op.create_index("ix_customer_contracts_customer_id", "customer_contracts", ["customer_id"])
    # Downloading data is for admins: the seeded non-admin roles lose it (the superadmin can grant it again).
    op.execute("""
        DELETE FROM role_permissions WHERE permission_code = 'export.data'
        AND role_id IN (SELECT id FROM roles WHERE code IN ('manager', 'finance'))
    """)


def downgrade() -> None:
    op.drop_index("ix_customer_contracts_customer_id", table_name="customer_contracts")
    op.drop_table("customer_contracts")
    op.drop_index("ix_payments_kind", table_name="payments")
    op.drop_column("payments", "kind")
    op.drop_column("customers", "install_fee_currency")
    op.drop_column("customers", "install_fee")
