"""Import every model so Alembic autogenerate and metadata.create_all see all tables."""

from app.models.audit import AuditLog
from app.models.iot import (
    BusDevice,
    BusTripSession,
    PresenceState,
    SensorEvent,
    SessionState,
    StudentBusPresence,
    TransportException,
    TransportRules,
)
from app.models.school import School
from app.models.student import Parent, RfidTag, Student, StudentJourney, StudentParentMapping
from app.models.transport import Bus, BusStatus, Driver, DriverAvailability, GpsLocation
from app.models.transport_ops import (
    AttendanceStatus,
    StudentAttendance,
    StudentTransportAssignment,
    StudentTrip,
    TransportRoute,
    TripDirection,
    TripStatus,
)
from app.models.user import ADMIN_DASHBOARD_ROLES, RefreshToken, Role, RoleName, User, UserRole

__all__ = [
    "ADMIN_DASHBOARD_ROLES",
    "AttendanceStatus",
    "AuditLog",
    "Bus",
    "BusDevice",
    "BusStatus",
    "BusTripSession",
    "Driver",
    "DriverAvailability",
    "GpsLocation",
    "Parent",
    "PresenceState",
    "RefreshToken",
    "RfidTag",
    "Role",
    "RoleName",
    "School",
    "SensorEvent",
    "SessionState",
    "Student",
    "StudentAttendance",
    "StudentBusPresence",
    "StudentJourney",
    "StudentParentMapping",
    "StudentTransportAssignment",
    "StudentTrip",
    "TransportException",
    "TransportRoute",
    "TransportRules",
    "TripDirection",
    "TripStatus",
    "User",
    "UserRole",
]
