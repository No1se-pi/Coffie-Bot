"""Save incomplete manual receipts until the photo is ready."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0028"
down_revision = "0027"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "receipts", sa.Column("is_draft", sa.Boolean(), nullable=False, server_default=sa.false())
    )
    op.add_column("receipts", sa.Column("draft_location_id", postgresql.UUID(as_uuid=True)))
    op.create_foreign_key(
        op.f("fk_receipts_draft_location_id_locations"),
        "receipts",
        "locations",
        ["draft_location_id"],
        ["id"],
    )
    op.create_check_constraint(
        op.f("ck_receipts_draft_state"),
        "receipts",
        "NOT is_draft OR (image_media_id IS NULL AND loyalty_operation_id IS NULL)",
    )


def downgrade() -> None:
    op.drop_constraint(op.f("ck_receipts_draft_state"), "receipts", type_="check")
    op.drop_constraint(
        op.f("fk_receipts_draft_location_id_locations"), "receipts", type_="foreignkey"
    )
    op.drop_column("receipts", "draft_location_id")
    op.drop_column("receipts", "is_draft")
