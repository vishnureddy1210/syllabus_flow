"""add_sm2_ease_factor_to_revision_schedules

Revision ID: a9c3e1f4b2d8
Revises: 1e50a63c7976
Create Date: 2026-12-18 20:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = "a9c3e1f4b2d8"
down_revision: Union[str, Sequence[str], None] = "1e50a63c7976"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "revision_schedules",
        sa.Column("ease_factor", sa.Float(), server_default="2.5", nullable=False),
    )


def downgrade() -> None:
    op.drop_column("revision_schedules", "ease_factor")
