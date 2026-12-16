"""Transport operations: routes, per-student assignments, daily school attendance and per-trip travel records.

School attendance (StudentAttendance) is deliberately independent of bus boarding (StudentTrip): a student who
boarded the bus is not marked present at school until attendance is recorded separately.
"""

import enum
import uuid
from datetime import date, datetime, time

from sqlalchemy import Date, DateTime, Float, ForeignKey, String, Time, UniqueConstraint, Uuid, false
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base
from app.models.base import SchoolScopedMixin, SoftDeleteMixin, TimestampMixin, UUIDPrimaryKeyMixin


class AttendanceStatus(str, enum.Enum):
    PRESENT = "PRESENT"
    ABSENT = "ABSENT"
    LATE = "LATE"
    ON_LEAVE = "ON_LEAVE"


class TripDirection(str, enum.Enum):
    MORNING = "MORNING"
    EVENING = "EVENING"


class TripStatus(str, enum.Enum):
    SCHEDULED = "SCHEDULED"
    BOARDED = "BOARDED"
    COMPLETED = "COMPLETED"
    MISSED = "MISSED"


class TransportRoute(UUIDPrimaryKeyMixin, TimestampMixin, SoftDeleteMixin, SchoolScopedMixin, Base):
    __tablename__ = "transport_routes"
    __table_args__ = (UniqueConstraint("school_id", "route_code", name="uq_transport_routes_school_code"),)

    route_code: Mapped[str] = mapped_column(String(16), nullable=False)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    bus_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("buses.id", ondelete="SET NULL"), index=True)
    driver_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("drivers.id", ondelete="SET NULL"), index=True)
    attendant_name: Mapped[str | None] = mapped_column(String(200))
    attendant_phone: Mapped[str | None] = mapped_column(String(32))
    morning_start_time: Mapped[time | None] = mapped_column(Time)
    school_arrival_time: Mapped[time | None] = mapped_column(Time)
    evening_departure_time: Mapped[time | None] = mapped_column(Time)


class StudentTransportAssignment(UUIDPrimaryKeyMixin, TimestampMixin, SchoolScopedMixin, Base):
    __tablename__ = "student_transport_assignments"
    __table_args__ = (UniqueConstraint("student_id", name="uq_transport_assignment_student"),)

    student_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("students.id", ondelete="CASCADE"), nullable=False)
    route_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("transport_routes.id", ondelete="CASCADE"),
                                                nullable=False, index=True)
    stop_name: Mapped[str | None] = mapped_column(String(200))
    pickup_location: Mapped[str | None] = mapped_column(String(300))
    pickup_latitude: Mapped[float | None] = mapped_column(Float)
    pickup_longitude: Mapped[float | None] = mapped_column(Float)
    pickup_time: Mapped[time | None] = mapped_column(Time)
    drop_location: Mapped[str | None] = mapped_column(String(300))
    drop_latitude: Mapped[float | None] = mapped_column(Float)
    drop_longitude: Mapped[float | None] = mapped_column(Float)
    drop_time: Mapped[time | None] = mapped_column(Time)


class StudentAttendance(UUIDPrimaryKeyMixin, TimestampMixin, SchoolScopedMixin, Base):
    __tablename__ = "student_attendance"
    __table_args__ = (UniqueConstraint("student_id", "attendance_date", name="uq_student_attendance_day"),)

    student_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("students.id", ondelete="CASCADE"),
                                                  nullable=False, index=True)
    attendance_date: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    status: Mapped[str] = mapped_column(String(16), nullable=False)
    marked_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    arrival_time: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    source: Mapped[str] = mapped_column(String(16), nullable=False, default="MANUAL")
    marked_by_user_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("users.id", ondelete="SET NULL"))
    remarks: Mapped[str | None] = mapped_column(String(300))


class StudentTrip(UUIDPrimaryKeyMixin, TimestampMixin, SchoolScopedMixin, Base):
    __tablename__ = "student_trips"
    __table_args__ = (UniqueConstraint("student_id", "trip_date", "direction", name="uq_student_trip_day_direction"),)

    student_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("students.id", ondelete="CASCADE"),
                                                  nullable=False, index=True)
    trip_date: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    direction: Mapped[str] = mapped_column(String(8), nullable=False)
    bus_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("buses.id", ondelete="SET NULL"), index=True)
    route_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("transport_routes.id", ondelete="SET NULL"))
    status: Mapped[str] = mapped_column(String(16), nullable=False, default=TripStatus.SCHEDULED.value)
    scheduled_time: Mapped[time | None] = mapped_column(Time)
    pickup_location: Mapped[str | None] = mapped_column(String(300))
    boarded_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    boarding_latitude: Mapped[float | None] = mapped_column(Float)
    boarding_longitude: Mapped[float | None] = mapped_column(Float)
    drop_location: Mapped[str | None] = mapped_column(String(300))
    dropped_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    drop_latitude: Mapped[float | None] = mapped_column(Float)
    drop_longitude: Mapped[float | None] = mapped_column(Float)
    handover_confirmed: Mapped[bool] = mapped_column(default=False, server_default=false(), nullable=False)
    handover_to: Mapped[str | None] = mapped_column(String(200))
    handover_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    source: Mapped[str] = mapped_column(String(16), nullable=False, default="RFID")
    assigned_bus_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("buses.id", ondelete="SET NULL"))
    assigned_route_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("transport_routes.id", ondelete="SET NULL"))
    is_unexpected_bus: Mapped[bool] = mapped_column(default=False, server_default=false(), nullable=False)
    # NOT_VERIFIED (legacy/seed), PENDING, CONFIRMED, NEEDS_REVIEW
    boarding_verification: Mapped[str | None] = mapped_column(String(16))
    drop_verification: Mapped[str | None] = mapped_column(String(16))
