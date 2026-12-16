"""RFID + IR sensor monitoring: devices, raw sensor events, bus trip lifecycle, per-student presence and exceptions.

Raw sensor events are immutable and never deleted. Student travel history (StudentTrip) is only written once a
boarding or drop has been verified against the bus trip lifecycle, so students playing in a parked bus never
produce boarding records.
"""

import enum
import uuid
from datetime import date, datetime
from typing import Any

from sqlalchemy import JSON, Date, DateTime, Float, ForeignKey, Integer, String, UniqueConstraint, Uuid, false
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base
from app.models.base import SchoolScopedMixin, SoftDeleteMixin, TimestampMixin, UUIDPrimaryKeyMixin


class SessionState(str, enum.Enum):
    PARKED = "PARKED"
    PREPARATION = "PREPARATION"
    BOARDING_PENDING = "BOARDING_PENDING"
    DEPARTURE_VERIFICATION = "DEPARTURE_VERIFICATION"
    TRAVELLING = "TRAVELLING"
    COMPLETED = "COMPLETED"


class PresenceState(str, enum.Enum):
    BOARDING_PENDING = "BOARDING_PENDING"
    BOARDING_CANCELLED = "BOARDING_CANCELLED"
    BOARDED = "BOARDED"
    AWAITING_DROP_VERIFICATION = "AWAITING_DROP_VERIFICATION"
    DROP_CONFIRMED = "DROP_CONFIRMED"
    SENSOR_VERIFICATION_REQUIRED = "SENSOR_VERIFICATION_REQUIRED"


class BusDevice(UUIDPrimaryKeyMixin, TimestampMixin, SoftDeleteMixin, SchoolScopedMixin, Base):
    __tablename__ = "bus_devices"
    __table_args__ = (UniqueConstraint("device_code", name="uq_bus_devices_code"),)

    device_code: Mapped[str] = mapped_column(String(64), nullable=False)
    bus_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("buses.id", ondelete="CASCADE"), nullable=False, index=True)
    api_key_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    is_simulator: Mapped[bool] = mapped_column(default=False, server_default=false(), nullable=False)
    firmware_version: Mapped[str | None] = mapped_column(String(32))
    last_seen_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_event_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_gps_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_ignition_on: Mapped[bool | None] = mapped_column(nullable=True)
    last_error: Mapped[str | None] = mapped_column(String(300))


class SensorEvent(UUIDPrimaryKeyMixin, TimestampMixin, SchoolScopedMixin, Base):
    __tablename__ = "sensor_events"
    __table_args__ = (UniqueConstraint("source_key", "event_uid", name="uq_sensor_events_source_uid"),)

    event_uid: Mapped[str] = mapped_column(String(80), nullable=False)
    source_key: Mapped[str] = mapped_column(String(80), nullable=False)
    device_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("bus_devices.id", ondelete="SET NULL"), index=True)
    bus_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("buses.id", ondelete="SET NULL"), index=True)
    session_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("bus_trip_sessions.id", ondelete="SET NULL"),
                                                         index=True)
    student_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("students.id", ondelete="SET NULL"), index=True)
    event_type: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    rfid_tag: Mapped[str | None] = mapped_column(String(128))
    direction: Mapped[str | None] = mapped_column(String(8))
    sensor_timestamp: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, index=True)
    received_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    latitude: Mapped[float | None] = mapped_column(Float)
    longitude: Mapped[float | None] = mapped_column(Float)
    speed_kmh: Mapped[float | None] = mapped_column(Float)
    ignition_on: Mapped[bool | None] = mapped_column(nullable=True)
    is_moving: Mapped[bool | None] = mapped_column(nullable=True)
    is_simulated: Mapped[bool] = mapped_column(default=False, server_default=false(), nullable=False)
    is_late_sync: Mapped[bool] = mapped_column(default=False, server_default=false(), nullable=False)
    source: Mapped[str] = mapped_column(String(16), nullable=False, default="DEVICE")
    processing_status: Mapped[str] = mapped_column(String(32), nullable=False, default="RECEIVED")
    correlated_event_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, nullable=True)
    presence_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, nullable=True, index=True)
    details: Mapped[dict[str, Any] | None] = mapped_column(JSON)


class BusTripSession(UUIDPrimaryKeyMixin, TimestampMixin, SchoolScopedMixin, Base):
    __tablename__ = "bus_trip_sessions"

    bus_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("buses.id", ondelete="CASCADE"), nullable=False, index=True)
    route_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("transport_routes.id", ondelete="SET NULL"))
    trip_date: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    direction: Mapped[str] = mapped_column(String(8), nullable=False)
    state: Mapped[str] = mapped_column(String(24), nullable=False, default=SessionState.PARKED.value)
    ignition_on: Mapped[bool | None] = mapped_column(nullable=True)
    is_moving: Mapped[bool] = mapped_column(default=False, server_default=false(), nullable=False)
    moving_since: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    moving_origin_latitude: Mapped[float | None] = mapped_column(Float)
    moving_origin_longitude: Mapped[float | None] = mapped_column(Float)
    last_latitude: Mapped[float | None] = mapped_column(Float)
    last_longitude: Mapped[float | None] = mapped_column(Float)
    last_speed_kmh: Mapped[float | None] = mapped_column(Float)
    last_event_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    departure_verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_departure_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    is_simulated: Mapped[bool] = mapped_column(default=False, server_default=false(), nullable=False)


class StudentBusPresence(UUIDPrimaryKeyMixin, TimestampMixin, SchoolScopedMixin, Base):
    __tablename__ = "student_bus_presence"
    __table_args__ = (UniqueConstraint("session_id", "student_id", name="uq_presence_session_student"),)

    session_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("bus_trip_sessions.id", ondelete="CASCADE"),
                                                  nullable=False, index=True)
    student_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("students.id", ondelete="CASCADE"), nullable=False,
                                                  index=True)
    bus_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("buses.id", ondelete="CASCADE"), nullable=False)
    assigned_bus_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("buses.id", ondelete="SET NULL"))
    trip_date: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    direction: Mapped[str] = mapped_column(String(8), nullable=False)
    state: Mapped[str] = mapped_column(String(32), nullable=False)
    is_unexpected_bus: Mapped[bool] = mapped_column(default=False, server_default=false(), nullable=False)
    entry_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    exit_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    cancelled_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    first_entry_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_entry_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    entry_latitude: Mapped[float | None] = mapped_column(Float)
    entry_longitude: Mapped[float | None] = mapped_column(Float)
    boarding_confirmed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_exit_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    exit_latitude: Mapped[float | None] = mapped_column(Float)
    exit_longitude: Mapped[float | None] = mapped_column(Float)
    drop_confirmed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    trip_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("student_trips.id", ondelete="SET NULL"))
    is_simulated: Mapped[bool] = mapped_column(default=False, server_default=false(), nullable=False)
    note: Mapped[str | None] = mapped_column(String(300))


class TransportException(UUIDPrimaryKeyMixin, TimestampMixin, SchoolScopedMixin, Base):
    __tablename__ = "transport_exceptions"
    __table_args__ = (UniqueConstraint("school_id", "dedupe_key", name="uq_transport_exception_dedupe"),)

    exception_type: Mapped[str] = mapped_column(String(40), nullable=False, index=True)
    severity: Mapped[str] = mapped_column(String(8), nullable=False, default="MEDIUM")
    status: Mapped[str] = mapped_column(String(12), nullable=False, default="OPEN", index=True)
    dedupe_key: Mapped[str] = mapped_column(String(200), nullable=False)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    message: Mapped[str | None] = mapped_column(String(500))
    student_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("students.id", ondelete="SET NULL"), index=True)
    bus_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("buses.id", ondelete="SET NULL"), index=True)
    device_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("bus_devices.id", ondelete="SET NULL"))
    session_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("bus_trip_sessions.id", ondelete="SET NULL"))
    presence_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("student_bus_presence.id", ondelete="SET NULL"))
    sensor_event_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("sensor_events.id", ondelete="SET NULL"))
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, index=True)
    occurrences: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    is_simulated: Mapped[bool] = mapped_column(default=False, server_default=false(), nullable=False)
    details: Mapped[dict[str, Any] | None] = mapped_column(JSON)
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    resolved_by_user_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("users.id", ondelete="SET NULL"))
    resolution: Mapped[str | None] = mapped_column(String(24))
    resolution_reason: Mapped[str | None] = mapped_column(String(500))


class TransportRules(UUIDPrimaryKeyMixin, TimestampMixin, SchoolScopedMixin, Base):
    """Per-school verification thresholds. Missing row = defaults in transport_rules.DEFAULT_RULES."""

    __tablename__ = "transport_rules"
    __table_args__ = (UniqueConstraint("school_id", name="uq_transport_rules_school"),)

    correlation_window_seconds: Mapped[int] = mapped_column(Integer, nullable=False, default=5)
    duplicate_rfid_window_seconds: Mapped[int] = mapped_column(Integer, nullable=False, default=30)
    departure_min_speed_kmh: Mapped[float] = mapped_column(Float, nullable=False, default=8.0)
    departure_min_moving_seconds: Mapped[int] = mapped_column(Integer, nullable=False, default=45)
    departure_min_distance_m: Mapped[float] = mapped_column(Float, nullable=False, default=150.0)
    stationary_speed_kmh: Mapped[float] = mapped_column(Float, nullable=False, default=3.0)
    geofence_latitude: Mapped[float | None] = mapped_column(Float)
    geofence_longitude: Mapped[float | None] = mapped_column(Float)
    geofence_radius_m: Mapped[float] = mapped_column(Float, nullable=False, default=200.0)
    drop_location_radius_m: Mapped[float] = mapped_column(Float, nullable=False, default=300.0)
    device_offline_minutes: Mapped[int] = mapped_column(Integer, nullable=False, default=5)
    max_future_skew_seconds: Mapped[int] = mapped_column(Integer, nullable=False, default=120)
    max_offline_sync_hours: Mapped[int] = mapped_column(Integer, nullable=False, default=72)
