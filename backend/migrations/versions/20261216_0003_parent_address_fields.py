"""Add structured parent address fields.

Revision ID: 20261216_0003
Revises: 0002_student_photo_parent_location
"""

import sqlalchemy as sa
from alembic import op

revision = "20261216_0003"
down_revision = "0002_student_photo_parent_location"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("parents", sa.Column("address_line", sa.String(length=300), nullable=True))
    op.add_column("parents", sa.Column("city", sa.String(length=100), nullable=True))
    op.add_column("parents", sa.Column("state", sa.String(length=100), nullable=True))
    op.add_column("parents", sa.Column("pincode", sa.String(length=10), nullable=True))


def downgrade() -> None:
    op.drop_column("parents", "pincode")
    op.drop_column("parents", "state")
    op.drop_column("parents", "city")
    op.drop_column("parents", "address_line")
