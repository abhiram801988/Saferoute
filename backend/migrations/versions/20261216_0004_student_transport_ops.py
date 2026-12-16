"""Student profile fields and transport operations tables (routes, assignments, attendance, trips).

Revision ID: 20261216_0004
Revises: 20261216_0003
"""

import sqlalchemy as sa
from alembic import op

revision = "20261216_0004"
down_revision = "20261216_0003"
branch_labels = None
depends_on = None


def _timestamps() -> list[sa.Column]:
    return [
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    ]


def _school_id() -> sa.Column:
    return sa.Column("school_id", sa.Uuid(), sa.ForeignKey("schools.id", ondelete="RESTRICT"), nullable=False, index=True)


def upgrade() -> None:
    op.add_column("students", sa.Column("date_of_birth", sa.Date(), nullable=True))
    op.add_column("students", sa.Column("gender", sa.String(length=16), nullable=True))
    op.add_column("students", sa.Column("roll_number", sa.String(length=16), nullable=True))

    op.create_table(
        "transport_routes",
        sa.Column("id", sa.Uuid(), primary_key=True),
        _school_id(),
        sa.Column("route_code", sa.String(length=16), nullable=False),
        sa.Column("name", sa.String(length=120), nullable=False),
        sa.Column("bus_id", sa.Uuid(), sa.ForeignKey("buses.id", ondelete="SET NULL"), index=True),
        sa.Column("driver_id", sa.Uuid(), sa.ForeignKey("drivers.id", ondelete="SET NULL"), index=True),
        sa.Column("attendant_name", sa.String(length=200)),
        sa.Column("attendant_phone", sa.String(length=32)),
        sa.Column("morning_start_time", sa.Time()),
        sa.Column("school_arrival_time", sa.Time()),
        sa.Column("evening_departure_time", sa.Time()),
        sa.Column("is_active", sa.Boolean(), server_default=sa.true(), nullable=False),
        sa.Column("deleted_at", sa.DateTime(timezone=True)),
        *_timestamps(),
        sa.UniqueConstraint("school_id", "route_code", name="uq_transport_routes_school_code"),
    )

    op.create_table(
        "student_transport_assignments",
        sa.Column("id", sa.Uuid(), primary_key=True),
        _school_id(),
        sa.Column("student_id", sa.Uuid(), sa.ForeignKey("students.id", ondelete="CASCADE"), nullable=False),
        sa.Column("route_id", sa.Uuid(), sa.ForeignKey("transport_routes.id", ondelete="CASCADE"), nullable=False,
                  index=True),
        sa.Column("stop_name", sa.String(length=200)),
        sa.Column("pickup_location", sa.String(length=300)),
        sa.Column("pickup_latitude", sa.Float()),
        sa.Column("pickup_longitude", sa.Float()),
        sa.Column("pickup_time", sa.Time()),
        sa.Column("drop_location", sa.String(length=300)),
        sa.Column("drop_latitude", sa.Float()),
        sa.Column("drop_longitude", sa.Float()),
        sa.Column("drop_time", sa.Time()),
        *_timestamps(),
        sa.UniqueConstraint("student_id", name="uq_transport_assignment_student"),
    )

    op.create_table(
        "student_attendance",
        sa.Column("id", sa.Uuid(), primary_key=True),
        _school_id(),
        sa.Column("student_id", sa.Uuid(), sa.ForeignKey("students.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("attendance_date", sa.Date(), nullable=False, index=True),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("marked_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("arrival_time", sa.DateTime(timezone=True)),
        sa.Column("source", sa.String(length=16), nullable=False),
        sa.Column("marked_by_user_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="SET NULL")),
        sa.Column("remarks", sa.String(length=300)),
        *_timestamps(),
        sa.UniqueConstraint("student_id", "attendance_date", name="uq_student_attendance_day"),
    )

    op.create_table(
        "student_trips",
        sa.Column("id", sa.Uuid(), primary_key=True),
        _school_id(),
        sa.Column("student_id", sa.Uuid(), sa.ForeignKey("students.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("trip_date", sa.Date(), nullable=False, index=True),
        sa.Column("direction", sa.String(length=8), nullable=False),
        sa.Column("bus_id", sa.Uuid(), sa.ForeignKey("buses.id", ondelete="SET NULL"), index=True),
        sa.Column("route_id", sa.Uuid(), sa.ForeignKey("transport_routes.id", ondelete="SET NULL")),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("scheduled_time", sa.Time()),
        sa.Column("pickup_location", sa.String(length=300)),
        sa.Column("boarded_at", sa.DateTime(timezone=True)),
        sa.Column("boarding_latitude", sa.Float()),
        sa.Column("boarding_longitude", sa.Float()),
        sa.Column("drop_location", sa.String(length=300)),
        sa.Column("dropped_at", sa.DateTime(timezone=True)),
        sa.Column("drop_latitude", sa.Float()),
        sa.Column("drop_longitude", sa.Float()),
        sa.Column("handover_confirmed", sa.Boolean(), server_default=sa.false(), nullable=False),
        sa.Column("handover_to", sa.String(length=200)),
        sa.Column("handover_at", sa.DateTime(timezone=True)),
        sa.Column("source", sa.String(length=16), nullable=False),
        *_timestamps(),
        sa.UniqueConstraint("student_id", "trip_date", "direction", name="uq_student_trip_day_direction"),
    )


def downgrade() -> None:
    op.drop_table("student_trips")
    op.drop_table("student_attendance")
    op.drop_table("student_transport_assignments")
    op.drop_table("transport_routes")
    op.drop_column("students", "roll_number")
    op.drop_column("students", "gender")
    op.drop_column("students", "date_of_birth")
