"""Store an optional guest message separately from the bulk bonus reason."""

import sqlalchemy as sa
from alembic import op

revision = "0022"
down_revision = "0021"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("bulk_bonus_batches", sa.Column("guest_message", sa.Text(), nullable=True))


def downgrade() -> None:
    raise RuntimeError("The bulk bonus journal must be preserved")
