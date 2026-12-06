"""Import every model so Alembic autogenerate and metadata.create_all see all tables."""

from app.models.audit import AuditLog
from app.models.school import School
from app.models.student import Parent, RfidTag, Student, StudentJourney, StudentParentMapping
from app.models.transport import Bus, BusStatus, Driver, DriverAvailability, GpsLocation
from app.models.user import ADMIN_DASHBOARD_ROLES, RefreshToken, Role, RoleName, User, UserRole

__all__ = [
    "ADMIN_DASHBOARD_ROLES",
    "AuditLog",
    "Bus",
    "BusStatus",
    "Driver",
    "DriverAvailability",
    "GpsLocation",
    "Parent",
    "RefreshToken",
    "RfidTag",
    "Role",
    "RoleName",
    "School",
    "Student",
    "StudentJourney",
    "StudentParentMapping",
    "User",
    "UserRole",
]
