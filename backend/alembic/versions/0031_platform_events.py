"""Platform attribution for new events only."""

import sqlalchemy as sa
from alembic import op

revision = "0031"
down_revision = "0030"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "platform_events",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, index=True),
        sa.Column("platform", sa.String(12), nullable=False),
        sa.Column("build", sa.String(16), nullable=False),
        sa.Column("kind", sa.String(24), nullable=False),
        sa.Column("user_id", sa.Uuid()),
        sa.Column("object_id", sa.Uuid(), unique=True),
        sa.Column("duration", sa.Integer()),
    )


def downgrade() -> None:
    op.drop_table("platform_events")
