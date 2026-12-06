import enum
import uuid
from datetime import date, datetime

from sqlalchemy import Date, DateTime, ForeignKey, Float, String, UniqueConstraint, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base
from app.models.base import SchoolScopedMixin, SoftDeleteMixin, TimestampMixin, UUIDPrimaryKeyMixin


class BusStatus(str, enum.Enum):
    IN_SERVICE = "IN_SERVICE"
    MAINTENANCE = "MAINTENANCE"
    OUT_OF_SERVICE = "OUT_OF_SERVICE"


class DriverAvailability(str, enum.Enum):
    AVAILABLE = "AVAILABLE"
    ON_TRIP = "ON_TRIP"
    OFF_DUTY = "OFF_DUTY"


class Bus(UUIDPrimaryKeyMixin, TimestampMixin, SoftDeleteMixin, SchoolScopedMixin, Base):
    __tablename__ = "buses"
    __table_args__ = (
        UniqueConstraint("school_id", "bus_code", name="uq_buses_school_code"),
        UniqueConstraint("registration_number", name="uq_buses_registration"),
    )

    bus_code: Mapped[str] = mapped_column(String(16), nullable=False)
    registration_number: Mapped[str] = mapped_column(String(20), nullable=False)
    seating_capacity: Mapped[int] = mapped_column(nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default=BusStatus.IN_SERVICE.value)


class Driver(UUIDPrimaryKeyMixin, TimestampMixin, SoftDeleteMixin, SchoolScopedMixin, Base):
    __tablename__ = "drivers"
    __table_args__ = (UniqueConstraint("school_id", "employee_code", name="uq_drivers_school_code"),)

    employee_code: Mapped[str] = mapped_column(String(32), nullable=False)
    full_name: Mapped[str] = mapped_column(String(200), nullable=False)
    phone: Mapped[str | None] = mapped_column(String(32))
    licence_number: Mapped[str] = mapped_column(String(32), nullable=False)
    licence_expiry_date: Mapped[date] = mapped_column(Date, nullable=False)
    availability_status: Mapped[str] = mapped_column(String(20), nullable=False, default=DriverAvailability.AVAILABLE.value)


class GpsLocation(UUIDPrimaryKeyMixin, TimestampMixin, SchoolScopedMixin, Base):
    __tablename__ = "gps_locations"

    bus_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("buses.id", ondelete="CASCADE"), nullable=False, index=True)
    latitude: Mapped[float] = mapped_column(Float, nullable=False)
    longitude: Mapped[float] = mapped_column(Float, nullable=False)
    speed_kmh: Mapped[float | None] = mapped_column(Float, nullable=True)
    heading: Mapped[float | None] = mapped_column(Float, nullable=True)
    gps_timestamp: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    source: Mapped[str] = mapped_column(String(32), nullable=False, default="DEVICE")
