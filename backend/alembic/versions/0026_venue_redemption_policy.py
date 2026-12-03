"""Support a venue-specific redemption cap and front-of-house-only venues."""

import sqlalchemy as sa
from alembic import op

revision = "0026"
down_revision = "0025"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("venues", sa.Column("redemption_percent_override", sa.Integer(), nullable=True))
    op.create_check_constraint(
        op.f("ck_venues_valid_redemption_override"),
        "venues",
        "redemption_percent_override BETWEEN 0 AND 100",
    )
    op.add_column(
        "venues",
        sa.Column(
            "online_orders_enabled",
            sa.Boolean(),
            nullable=False,
            server_default=sa.true(),
        ),
    )


def downgrade() -> None:
    op.drop_column("venues", "online_orders_enabled")
    op.drop_constraint(op.f("ck_venues_valid_redemption_override"), "venues", type_="check")
    op.drop_column("venues", "redemption_percent_override")
