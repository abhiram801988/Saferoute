"""add student photo and parent location fields

Revision ID: 0002_student_photo_parent_location
Revises: 0001
Create Date: 2026-12-07 00:00:00.000000+00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0002_student_photo_parent_location"
down_revision: str | None = "0001"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("students", sa.Column("photo_url", sa.String(length=500), nullable=True))
    op.add_column("parents", sa.Column("address", sa.String(length=500), nullable=True))
    op.add_column("parents", sa.Column("latitude", sa.Float(), nullable=True))
    op.add_column("parents", sa.Column("longitude", sa.Float(), nullable=True))


def downgrade() -> None:
    op.drop_column("parents", "longitude")
    op.drop_column("parents", "latitude")
    op.drop_column("parents", "address")
    op.drop_column("students", "photo_url")
