"""RFID + IR sensor monitoring: devices, raw sensor events, bus trip sessions, student presence, exceptions, rules.

Revision ID: 20261216_0005
Revises: 20261216_0004
"""

import sqlalchemy as sa
from alembic import op

revision = "20261216_0005"
down_revision = "20261216_0004"
branch_labels = None
depends_on = None


def _common() -> list[sa.Column]:
    return [
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("school_id", sa.Uuid(), sa.ForeignKey("schools.id", ondelete="RESTRICT"), nullable=False, index=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    ]


def _fk(name: str, table: str, ondelete: str = "SET NULL", nullable: bool = True, index: bool = False) -> sa.Column:
    return sa.Column(name, sa.Uuid(), sa.ForeignKey(f"{table}.id", ondelete=ondelete), nullable=nullable, index=index)


def _flag(name: str) -> sa.Column:
    return sa.Column(name, sa.Boolean(), server_default=sa.false(), nullable=False)


def upgrade() -> None:
    op.add_column("student_trips", _fk("assigned_bus_id", "buses"))
    op.add_column("student_trips", _fk("assigned_route_id", "transport_routes"))
    op.add_column("student_trips", _flag("is_unexpected_bus"))
    op.add_column("student_trips", sa.Column("boarding_verification", sa.String(16)))
    op.add_column("student_trips", sa.Column("drop_verification", sa.String(16)))

    op.create_table(
        "bus_devices", *_common(),
        sa.Column("device_code", sa.String(64), nullable=False),
        _fk("bus_id", "buses", "CASCADE", nullable=False, index=True),
        sa.Column("api_key_hash", sa.String(64), nullable=False),
        _flag("is_simulator"),
        sa.Column("firmware_version", sa.String(32)),
        sa.Column("last_seen_at", sa.DateTime(timezone=True)),
        sa.Column("last_event_at", sa.DateTime(timezone=True)),
        sa.Column("last_gps_at", sa.DateTime(timezone=True)),
        sa.Column("last_ignition_on", sa.Boolean()),
        sa.Column("last_error", sa.String(300)),
        sa.Column("is_active", sa.Boolean(), server_default=sa.true(), nullable=False),
        sa.Column("deleted_at", sa.DateTime(timezone=True)),
        sa.UniqueConstraint("device_code", name="uq_bus_devices_code"),
    )

    op.create_table(
        "bus_trip_sessions", *_common(),
        _fk("bus_id", "buses", "CASCADE", nullable=False, index=True),
        _fk("route_id", "transport_routes"),
        sa.Column("trip_date", sa.Date(), nullable=False, index=True),
        sa.Column("direction", sa.String(8), nullable=False),
        sa.Column("state", sa.String(24), nullable=False),
        sa.Column("ignition_on", sa.Boolean()),
        _flag("is_moving"),
        sa.Column("moving_since", sa.DateTime(timezone=True)),
        sa.Column("moving_origin_latitude", sa.Float()),
        sa.Column("moving_origin_longitude", sa.Float()),
        sa.Column("last_latitude", sa.Float()),
        sa.Column("last_longitude", sa.Float()),
        sa.Column("last_speed_kmh", sa.Float()),
        sa.Column("last_event_at", sa.DateTime(timezone=True)),
        sa.Column("departure_verified_at", sa.DateTime(timezone=True)),
        sa.Column("last_departure_at", sa.DateTime(timezone=True)),
        sa.Column("completed_at", sa.DateTime(timezone=True)),
        _flag("is_simulated"),
    )

    op.create_table(
        "sensor_events", *_common(),
        sa.Column("event_uid", sa.String(80), nullable=False),
        sa.Column("source_key", sa.String(80), nullable=False),
        _fk("device_id", "bus_devices", index=True),
        _fk("bus_id", "buses", index=True),
        _fk("session_id", "bus_trip_sessions", index=True),
        _fk("student_id", "students", index=True),
        sa.Column("event_type", sa.String(32), nullable=False, index=True),
        sa.Column("rfid_tag", sa.String(128)),
        sa.Column("direction", sa.String(8)),
        sa.Column("sensor_timestamp", sa.DateTime(timezone=True), nullable=False, index=True),
        sa.Column("received_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("latitude", sa.Float()),
        sa.Column("longitude", sa.Float()),
        sa.Column("speed_kmh", sa.Float()),
        sa.Column("ignition_on", sa.Boolean()),
        sa.Column("is_moving", sa.Boolean()),
        _flag("is_simulated"),
        _flag("is_late_sync"),
        sa.Column("source", sa.String(16), nullable=False),
        sa.Column("processing_status", sa.String(32), nullable=False),
        sa.Column("correlated_event_id", sa.Uuid()),
        sa.Column("presence_id", sa.Uuid(), index=True),
        sa.Column("details", sa.JSON()),
        sa.UniqueConstraint("source_key", "event_uid", name="uq_sensor_events_source_uid"),
    )

    op.create_table(
        "student_bus_presence", *_common(),
        _fk("session_id", "bus_trip_sessions", "CASCADE", nullable=False, index=True),
        _fk("student_id", "students", "CASCADE", nullable=False, index=True),
        _fk("bus_id", "buses", "CASCADE", nullable=False),
        _fk("assigned_bus_id", "buses"),
        sa.Column("trip_date", sa.Date(), nullable=False, index=True),
        sa.Column("direction", sa.String(8), nullable=False),
        sa.Column("state", sa.String(32), nullable=False),
        _flag("is_unexpected_bus"),
        sa.Column("entry_count", sa.Integer(), nullable=False),
        sa.Column("exit_count", sa.Integer(), nullable=False),
        sa.Column("cancelled_count", sa.Integer(), nullable=False),
        sa.Column("first_entry_at", sa.DateTime(timezone=True)),
        sa.Column("last_entry_at", sa.DateTime(timezone=True)),
        sa.Column("entry_latitude", sa.Float()),
        sa.Column("entry_longitude", sa.Float()),
        sa.Column("boarding_confirmed_at", sa.DateTime(timezone=True)),
        sa.Column("last_exit_at", sa.DateTime(timezone=True)),
        sa.Column("exit_latitude", sa.Float()),
        sa.Column("exit_longitude", sa.Float()),
        sa.Column("drop_confirmed_at", sa.DateTime(timezone=True)),
        _fk("trip_id", "student_trips"),
        _flag("is_simulated"),
        sa.Column("note", sa.String(300)),
        sa.UniqueConstraint("session_id", "student_id", name="uq_presence_session_student"),
    )

    op.create_table(
        "transport_exceptions", *_common(),
        sa.Column("exception_type", sa.String(40), nullable=False, index=True),
        sa.Column("severity", sa.String(8), nullable=False),
        sa.Column("status", sa.String(12), nullable=False, index=True),
        sa.Column("dedupe_key", sa.String(200), nullable=False),
        sa.Column("title", sa.String(200), nullable=False),
        sa.Column("message", sa.String(500)),
        _fk("student_id", "students", index=True),
        _fk("bus_id", "buses", index=True),
        _fk("device_id", "bus_devices"),
        _fk("session_id", "bus_trip_sessions"),
        _fk("presence_id", "student_bus_presence"),
        _fk("sensor_event_id", "sensor_events"),
        sa.Column("occurred_at", sa.DateTime(timezone=True), nullable=False, index=True),
        sa.Column("occurrences", sa.Integer(), nullable=False),
        _flag("is_simulated"),
        sa.Column("details", sa.JSON()),
        sa.Column("resolved_at", sa.DateTime(timezone=True)),
        _fk("resolved_by_user_id", "users"),
        sa.Column("resolution", sa.String(24)),
        sa.Column("resolution_reason", sa.String(500)),
        sa.UniqueConstraint("school_id", "dedupe_key", name="uq_transport_exception_dedupe"),
    )

    op.create_table(
        "transport_rules", *_common(),
        sa.Column("correlation_window_seconds", sa.Integer(), nullable=False),
        sa.Column("duplicate_rfid_window_seconds", sa.Integer(), nullable=False),
        sa.Column("departure_min_speed_kmh", sa.Float(), nullable=False),
        sa.Column("departure_min_moving_seconds", sa.Integer(), nullable=False),
        sa.Column("departure_min_distance_m", sa.Float(), nullable=False),
        sa.Column("stationary_speed_kmh", sa.Float(), nullable=False),
        sa.Column("geofence_latitude", sa.Float()),
        sa.Column("geofence_longitude", sa.Float()),
        sa.Column("geofence_radius_m", sa.Float(), nullable=False),
        sa.Column("drop_location_radius_m", sa.Float(), nullable=False),
        sa.Column("device_offline_minutes", sa.Integer(), nullable=False),
        sa.Column("max_future_skew_seconds", sa.Integer(), nullable=False),
        sa.Column("max_offline_sync_hours", sa.Integer(), nullable=False),
        sa.UniqueConstraint("school_id", name="uq_transport_rules_school"),
    )


def downgrade() -> None:
    op.drop_table("transport_rules")
    op.drop_table("transport_exceptions")
    op.drop_table("student_bus_presence")
    op.drop_table("sensor_events")
    op.drop_table("bus_trip_sessions")
    op.drop_table("bus_devices")
    for column in ("drop_verification", "boarding_verification", "is_unexpected_bus", "assigned_route_id",
                   "assigned_bus_id"):
        op.drop_column("student_trips", column)
