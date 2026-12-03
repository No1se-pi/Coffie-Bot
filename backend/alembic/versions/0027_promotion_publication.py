"""Extend existing promotions with editorial publication settings."""

import sqlalchemy as sa
from alembic import op

revision = "0027"
down_revision = "0026"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "promotions",
        sa.Column("material_type", sa.String(16), nullable=False, server_default="promotion"),
    )
    op.add_column(
        "promotions",
        sa.Column("organization_wide", sa.Boolean(), nullable=False, server_default=sa.false()),
    )
    op.add_column(
        "promotions",
        sa.Column("pinned", sa.Boolean(), nullable=False, server_default=sa.false()),
    )
    op.add_column(
        "promotions",
        sa.Column("display_order", sa.Integer(), nullable=False, server_default="0"),
    )
    op.create_check_constraint(
        op.f("ck_promotions_valid_material_type"),
        "promotions",
        "material_type IN ('promotion', 'news', 'greeting')",
    )
    op.create_check_constraint(
        op.f("ck_promotions_pricing_material_type"),
        "promotions",
        "NOT pricing_enabled OR material_type = 'promotion'",
    )


def downgrade() -> None:
    op.drop_constraint(op.f("ck_promotions_pricing_material_type"), "promotions", type_="check")
    op.drop_constraint(op.f("ck_promotions_valid_material_type"), "promotions", type_="check")
    for column in ("display_order", "pinned", "organization_wide", "material_type"):
        op.drop_column("promotions", column)
