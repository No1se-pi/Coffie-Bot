"""Short-lived browser login challenges, no plaintext codes."""

import sqlalchemy as sa
from alembic import op

revision = "0030"
down_revision = "0029"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "browser_challenges",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, index=True),
        sa.Column("user_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="CASCADE"), index=True),
        sa.Column("telegram_id", sa.BigInteger()),
        sa.Column("source", sa.String(64), nullable=False, index=True),
        sa.Column("binding", sa.String(64), nullable=False),
        sa.Column("digest", sa.String(64), nullable=False),
        sa.Column("attempts", sa.SmallInteger(), nullable=False),
        sa.Column("used", sa.Boolean(), nullable=False),
    )


def downgrade() -> None:
    op.drop_table("browser_challenges")
