"""add_subject_sharing_columns

Revision ID: b4d2e8f1c9a0
Revises: a9c3e1f4b2d8
Create Date: 2026-12-18 20:30:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = "b4d2e8f1c9a0"
down_revision: Union[str, Sequence[str], None] = "a9c3e1f4b2d8"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("subjects", sa.Column("share_token", sa.String(length=32), nullable=True))
    op.add_column(
        "subjects",
        sa.Column("is_shared", sa.Boolean(), server_default="false", nullable=False),
    )
    op.create_index("ix_subjects_share_token", "subjects", ["share_token"], unique=True)


def downgrade() -> None:
    op.drop_index("ix_subjects_share_token", table_name="subjects")
    op.drop_column("subjects", "is_shared")
    op.drop_column("subjects", "share_token")
