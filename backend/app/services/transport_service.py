"""Transport operations logic shared by the student profile APIs and the RFID device endpoint.

All timestamps are stored in UTC. "Today" and the morning/evening split are evaluated in the school's
configured timezone. School attendance and bus boarding are tracked independently: boarding never marks a
student present.
"""

import math
import uuid
from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import (
    AttendanceStatus,
    Bus,
    GpsLocation,
    School,
    StudentAttendance,
    StudentTransportAssignment,
    StudentTrip,
    TransportRoute,
    TripDirection,
    TripStatus,
)

MORNING_CUTOFF_HOUR = 12
GPS_STALE_AFTER = timedelta(minutes=10)
GPS_LOCATION_MATCH_WINDOW = timedelta(minutes=15)
PRESENT_STATUSES = {AttendanceStatus.PRESENT.value, AttendanceStatus.LATE.value}
NOT_TRAVELLING_STATUSES = {AttendanceStatus.ABSENT.value, AttendanceStatus.ON_LEAVE.value}

TRANSPORT_STATUS_LABELS = {
    "NOT_ASSIGNED": "No bus assigned",
    "NOT_TRAVELLING": "Not travelling today",
    "NOT_YET_BOARDED": "Not yet boarded",
    "MISSED_PICKUP": "Missed morning pickup",
    "BOARDED_BUS": "Boarded the bus",
    "DROPPED_AT_SCHOOL": "Dropped at school",
    "REACHED_SCHOOL": "Reached school",
    "BOARDED_RETURN": "Boarded for return journey",
    "DROPPED_AT_HOME": "Dropped at home",
}
TRAVELLING_STATUSES = {"BOARDED_BUS", "BOARDED_RETURN"}


def as_utc(value: datetime | None) -> datetime | None:
    """SQLite returns naive datetimes even for timezone-aware columns; they are always stored as UTC."""
    if value is None:
        return None
    return value.replace(tzinfo=UTC) if value.tzinfo is None else value.astimezone(UTC)


def iso_utc(value: datetime | None) -> str | None:
    value = as_utc(value)
    return value.isoformat().replace("+00:00", "Z") if value else None


def school_zone(school: School | None) -> ZoneInfo:
    try:
        return ZoneInfo(school.timezone if school and school.timezone else "Asia/Kolkata")
    except ZoneInfoNotFoundError:
        return ZoneInfo("UTC")


def school_today(school: School | None, now: datetime | None = None) -> date:
    return (now or datetime.now(UTC)).astimezone(school_zone(school)).date()


def direction_for(local_moment: datetime) -> str:
    return TripDirection.MORNING.value if local_moment.hour < MORNING_CUTOFF_HOUR else TripDirection.EVENING.value


def local_datetime(school: School | None, day: date, at: time | None) -> datetime | None:
    if at is None:
        return None
    return datetime.combine(day, at, tzinfo=school_zone(school)).astimezone(UTC)


def transport_status(
    assignment: StudentTransportAssignment | None,
    attendance: StudentAttendance | None,
    morning: StudentTrip | None,
    evening: StudentTrip | None,
) -> str:
    if evening and evening.dropped_at:
        return "DROPPED_AT_HOME"
    if evening and evening.boarded_at:
        return "BOARDED_RETURN"
    if morning and morning.dropped_at:
        if attendance and attendance.status in PRESENT_STATUSES:
            return "REACHED_SCHOOL"
        return "DROPPED_AT_SCHOOL"
    if morning and morning.boarded_at:
        return "BOARDED_BUS"
    if attendance and attendance.status in NOT_TRAVELLING_STATUSES:
        return "NOT_TRAVELLING"
    if morning and morning.status == TripStatus.MISSED.value:
        return "MISSED_PICKUP"
    if assignment is None:
        return "NOT_ASSIGNED"
    return "NOT_YET_BOARDED"


def trip_flags(trip: StudentTrip, today: date) -> dict:
    past = trip.trip_date < today
    missed_boarding = trip.status == TripStatus.MISSED.value or (past and trip.boarded_at is None)
    missing_drop = trip.boarded_at is not None and (
        (trip.dropped_at is None and past)
        or (trip.direction == TripDirection.EVENING.value and trip.dropped_at is not None and not trip.handover_confirmed)
        or trip.drop_verification == "NEEDS_REVIEW"
    )
    return {"missed_boarding": missed_boarding, "missing_drop_confirmation": missing_drop}


def serialize_trip(trip: StudentTrip, today: date, buses: dict[uuid.UUID, Bus],
                   routes: dict[uuid.UUID, TransportRoute]) -> dict:
    bus = buses.get(trip.bus_id) if trip.bus_id else None
    route = routes.get(trip.route_id) if trip.route_id else None
    assigned_bus = buses.get(trip.assigned_bus_id) if trip.assigned_bus_id else None
    assigned_route = routes.get(trip.assigned_route_id) if trip.assigned_route_id else None
    return {
        "id": str(trip.id),
        "trip_date": trip.trip_date.isoformat(),
        "direction": trip.direction,
        "status": trip.status,
        "bus_code": bus.bus_code if bus else None,
        "bus_registration": bus.registration_number if bus else None,
        "route_code": route.route_code if route else None,
        "assigned_bus_code": assigned_bus.bus_code if assigned_bus else None,
        "assigned_route_code": assigned_route.route_code if assigned_route else None,
        "is_unexpected_bus": trip.is_unexpected_bus,
        "boarding_verification": trip.boarding_verification or "NOT_VERIFIED",
        "drop_verification": trip.drop_verification or ("NOT_VERIFIED" if trip.dropped_at else None),
        "scheduled_time": trip.scheduled_time.strftime("%H:%M") if trip.scheduled_time else None,
        "pickup_location": trip.pickup_location,
        "boarded_at": iso_utc(trip.boarded_at),
        "boarding_location": _point(trip.boarding_latitude, trip.boarding_longitude),
        "drop_location": trip.drop_location,
        "dropped_at": iso_utc(trip.dropped_at),
        "drop_point": _point(trip.drop_latitude, trip.drop_longitude),
        "handover_confirmed": trip.handover_confirmed,
        "handover_to": trip.handover_to,
        "handover_at": iso_utc(trip.handover_at),
        "source": trip.source,
        **trip_flags(trip, today),
    }


def serialize_attendance(record: StudentAttendance | None, today: date) -> dict:
    if record is None:
        return {"date": today.isoformat(), "status": "NOT_MARKED", "marked_at": None, "arrival_time": None,
                "source": None, "remarks": None}
    return {
        "date": record.attendance_date.isoformat(),
        "status": record.status,
        "marked_at": iso_utc(record.marked_at),
        "arrival_time": iso_utc(record.arrival_time),
        "source": record.source,
        "remarks": record.remarks,
    }


def _point(lat: float | None, lng: float | None) -> dict | None:
    return None if lat is None or lng is None else {"latitude": lat, "longitude": lng}


def haversine_km(a_lat: float, a_lng: float, b_lat: float, b_lng: float) -> float:
    radius = 6371.0
    d_lat = math.radians(b_lat - a_lat)
    d_lng = math.radians(b_lng - a_lng)
    h = math.sin(d_lat / 2) ** 2 + math.cos(math.radians(a_lat)) * math.cos(math.radians(b_lat)) * math.sin(d_lng / 2) ** 2
    return 2 * radius * math.asin(math.sqrt(h))


def latest_gps(db: Session, school_id: uuid.UUID, bus_id: uuid.UUID | None) -> GpsLocation | None:
    if bus_id is None:
        return None
    return db.scalars(
        select(GpsLocation)
        .where(GpsLocation.bus_id == bus_id, GpsLocation.school_id == school_id)
        .order_by(GpsLocation.gps_timestamp.desc())
        .limit(1)
    ).first()

