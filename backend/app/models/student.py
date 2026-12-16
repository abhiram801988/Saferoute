import uuid
from datetime import date, datetime

from sqlalchemy import Date, DateTime, ForeignKey, String, UniqueConstraint, Uuid, false
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base
from app.models.base import SchoolScopedMixin, SoftDeleteMixin, TimestampMixin, UUIDPrimaryKeyMixin


class Student(UUIDPrimaryKeyMixin, TimestampMixin, SoftDeleteMixin, SchoolScopedMixin, Base):
    __tablename__ = "students"
    __table_args__ = (
        UniqueConstraint("school_id", "student_code", name="uq_students_school_code"),
        UniqueConstraint("school_id", "admission_number", name="uq_students_school_admission"),
    )

    student_code: Mapped[str] = mapped_column(String(32), nullable=False)
    admission_number: Mapped[str] = mapped_column(String(32), nullable=False)
    first_name: Mapped[str] = mapped_column(String(100), nullable=False)
    last_name: Mapped[str] = mapped_column(String(100), nullable=False)
    class_name: Mapped[str] = mapped_column(String(20), nullable=False)
    section: Mapped[str] = mapped_column(String(10), nullable=False)
    photo_url: Mapped[str | None] = mapped_column(String(500), nullable=True)
    date_of_birth: Mapped[date | None] = mapped_column(Date, nullable=True)
    gender: Mapped[str | None] = mapped_column(String(16), nullable=True)
    roll_number: Mapped[str | None] = mapped_column(String(16), nullable=True)


class Parent(UUIDPrimaryKeyMixin, TimestampMixin, SoftDeleteMixin, SchoolScopedMixin, Base):
    __tablename__ = "parents"

    user_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("users.id", ondelete="SET NULL"), unique=True)
    full_name: Mapped[str] = mapped_column(String(200), nullable=False)
    phone: Mapped[str | None] = mapped_column(String(32))
    email: Mapped[str | None] = mapped_column(String(254))
    address: Mapped[str | None] = mapped_column(String(500))
    address_line: Mapped[str | None] = mapped_column(String(300))
    city: Mapped[str | None] = mapped_column(String(100))
    state: Mapped[str | None] = mapped_column(String(100))
    pincode: Mapped[str | None] = mapped_column(String(10))
    latitude: Mapped[float | None] = mapped_column(nullable=True)
    longitude: Mapped[float | None] = mapped_column(nullable=True)


class StudentParentMapping(UUIDPrimaryKeyMixin, TimestampMixin, SchoolScopedMixin, Base):
    __tablename__ = "student_parent_mappings"
    __table_args__ = (UniqueConstraint("student_id", "parent_id", name="uq_student_parent"),)

    student_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("students.id", ondelete="CASCADE"), nullable=False, index=True)
    parent_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("parents.id", ondelete="CASCADE"), nullable=False, index=True)
    relationship_type: Mapped[str] = mapped_column(String(30), nullable=False, default="GUARDIAN")
    is_primary: Mapped[bool] = mapped_column(default=False, server_default=false(), nullable=False)


class StudentJourney(UUIDPrimaryKeyMixin, TimestampMixin, SoftDeleteMixin, SchoolScopedMixin, Base):
    __tablename__ = "student_journeys"
    __table_args__ = (UniqueConstraint("school_id", "student_id", name="uq_student_journey_active_student"),)

    student_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("students.id", ondelete="CASCADE"), nullable=False, index=True)
    bus_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("buses.id", ondelete="SET NULL"), nullable=True, index=True)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="WAITING_FOR_PICKUP")
    last_event_type: Mapped[str | None] = mapped_column(String(32), nullable=True)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    ended_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class RfidTag(UUIDPrimaryKeyMixin, TimestampMixin, SoftDeleteMixin, SchoolScopedMixin, Base):
    __tablename__ = "rfid_tags"
    __table_args__ = (UniqueConstraint("school_id", "tag_code", name="uq_rfid_school_tag_code"),)

    student_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("students.id", ondelete="CASCADE"), nullable=False, index=True)
    tag_code: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    last_seen_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
