"""Link manually confirmed receipts to their loyalty purchase."""

import sqlalchemy as sa
from alembic import op

revision = "0023"
down_revision = "0022"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("receipts", sa.Column("loyalty_operation_id", sa.Uuid(), nullable=True))
    op.create_foreign_key(
        "fk_receipts_loyalty_operation_id_loyalty_operations",
        "receipts",
        "loyalty_operations",
        ["loyalty_operation_id"],
        ["id"],
    )
    op.create_unique_constraint(
        "uq_receipts_loyalty_operation_id", "receipts", ["loyalty_operation_id"]
    )


def downgrade() -> None:
    raise RuntimeError("Receipt operation links must be preserved")
