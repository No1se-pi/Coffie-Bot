"""Record venue shifts and the staff selected in a review."""

import sqlalchemy as sa
from alembic import op

revision = "0025"
down_revision = "0024"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "review_shifts",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("venue_id", sa.Uuid(), sa.ForeignKey("venues.id"), nullable=False),
        sa.Column("starts_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("ends_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("staff_ids", sa.JSON(), nullable=False),
        sa.CheckConstraint("ends_at > starts_at", name="valid_window"),
    )
    op.create_index("ix_review_shifts_venue_time", "review_shifts", ["venue_id", "starts_at"])
    op.add_column(
        "public_reviews",
        sa.Column("reviewed_staff", sa.JSON(), nullable=False, server_default=sa.text("'[]'")),
    )


def downgrade() -> None:
    raise RuntimeError("Review and shift information must be preserved")
