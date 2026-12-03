"""Associate a service review with a completed receipt."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0029"
down_revision = "0028"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("public_reviews", sa.Column("receipt_id", postgresql.UUID(as_uuid=True)))
    op.create_foreign_key(
        op.f("fk_public_reviews_receipt_id_receipts"),
        "public_reviews",
        "receipts",
        ["receipt_id"],
        ["id"],
    )
    op.create_check_constraint(
        op.f("ck_public_reviews_single_purchase"),
        "public_reviews",
        "order_id IS NULL OR receipt_id IS NULL",
    )
    op.create_unique_constraint("user_receipt_review", "public_reviews", ["user_id", "receipt_id"])


def downgrade() -> None:
    op.drop_constraint("user_receipt_review", "public_reviews", type_="unique")
    op.drop_constraint(op.f("ck_public_reviews_single_purchase"), "public_reviews", type_="check")
    op.drop_constraint(
        op.f("fk_public_reviews_receipt_id_receipts"), "public_reviews", type_="foreignkey"
    )
    op.drop_column("public_reviews", "receipt_id")
