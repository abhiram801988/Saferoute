"""Student search, complete student profile, travel history and daily transport operations (admin only).

Everything is read from the database for the signed-in admin's school. Nothing is hardcoded: missing data is
returned as null / NOT_MARKED / unavailable so the UI can show an honest empty state.
"""

import re
import uuid
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, time
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request, status
from pydantic import BaseModel, ConfigDict, Field, model_validator
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.deps import DbSession, require_roles
from app.core.errors import ApiError
from app.core.responses import ERROR_RESPONSES, SuccessResponse, ok
from app.models import (
    AttendanceStatus,
    Bus,
    BusTripSession,
    Driver,
    Parent,
    PresenceState,
    RoleName,
    School,
    SensorEvent,
    Student,
    StudentAttendance,
    StudentBusPresence,
    StudentParentMapping,
    StudentTransportAssignment,
    StudentTrip,
    TransportRoute,
    TripDirection,
    User,
)
from app.services import transport_service as ts
from app.services.sensor_processor import PRESENCE_STATUS_LABELS, presence_status

router = APIRouter(tags=["Student profiles"])
AdminUser = Annotated[User, Depends(require_roles(RoleName.SCHOOL_ADMIN, RoleName.TRANSPORT_MANAGER))]

SEARCH_FILTERS = ("present", "absent", "late", "on_leave", "not_marked", "boarded", "not_boarded",
                  "reached_school", "dropped_off", "travelling", "unassigned")
SORT_KEYS = {
    "name": lambda row: (row["name"].lower(),),
    "student_code": lambda row: (row["student_code"].lower(),),
    "class": lambda row: (_class_sort(row["class_name"]), row["section"], row["name"].lower()),
    "attendance": lambda row: (row["attendance_status"], row["name"].lower()),
    "transport": lambda row: (row["transport_status"], row["name"].lower()),
    "bus": lambda row: (row["bus_code"] or "~", row["name"].lower()),
}


def _class_sort(value: str) -> tuple:
    return (0, int(value), "") if value.isdigit() else (1, 0, value)


def _digits(value: str | None) -> str:
    return re.sub(r"\D", "", value or "")


@dataclass
class SchoolContext:
    school: School | None
    today: date
    students: list[Student]
    parents_by_student: dict[uuid.UUID, list[tuple[StudentParentMapping, Parent]]] = field(default_factory=dict)
    assignments: dict[uuid.UUID, StudentTransportAssignment] = field(default_factory=dict)
    routes: dict[uuid.UUID, TransportRoute] = field(default_factory=dict)
    buses: dict[uuid.UUID, Bus] = field(default_factory=dict)
    drivers: dict[uuid.UUID, Driver] = field(default_factory=dict)
    attendance: dict[uuid.UUID, StudentAttendance] = field(default_factory=dict)
    trips: dict[tuple[uuid.UUID, str], StudentTrip] = field(default_factory=dict)


def _load_context(db: Session, school_id: uuid.UUID, student_id: uuid.UUID | None = None) -> SchoolContext:
    school = db.get(School, school_id)
    today = ts.school_today(school)
    student_query = select(Student).where(
        Student.school_id == school_id, Student.is_active.is_(True), Student.deleted_at.is_(None)
    )
    if student_id is not None:
        student_query = student_query.where(Student.id == student_id)
    students = list(db.scalars(student_query).all())
    ctx = SchoolContext(school=school, today=today, students=students)

    parents = {
        parent.id: parent
        for parent in db.scalars(
            select(Parent).where(Parent.school_id == school_id, Parent.is_active.is_(True), Parent.deleted_at.is_(None))
        )
    }
    for mapping in db.scalars(select(StudentParentMapping).where(StudentParentMapping.school_id == school_id)):
        parent = parents.get(mapping.parent_id)
        if parent is not None:
            ctx.parents_by_student.setdefault(mapping.student_id, []).append((mapping, parent))
    for links in ctx.parents_by_student.values():
        links.sort(key=lambda link: (not link[0].is_primary, link[1].full_name.lower()))

    ctx.assignments = {
        row.student_id: row
        for row in db.scalars(select(StudentTransportAssignment).where(StudentTransportAssignment.school_id == school_id))
    }
    ctx.routes = {
        row.id: row
        for row in db.scalars(select(TransportRoute).where(TransportRoute.school_id == school_id,
                                                           TransportRoute.deleted_at.is_(None)))
    }
    ctx.buses = {row.id: row for row in db.scalars(select(Bus).where(Bus.school_id == school_id))}
    ctx.drivers = {row.id: row for row in db.scalars(select(Driver).where(Driver.school_id == school_id))}
    ctx.attendance = {
        row.student_id: row
        for row in db.scalars(select(StudentAttendance).where(StudentAttendance.school_id == school_id,
                                                              StudentAttendance.attendance_date == today))
    }
    ctx.trips = {
        (row.student_id, row.direction): row
        for row in db.scalars(select(StudentTrip).where(StudentTrip.school_id == school_id, StudentTrip.trip_date == today))
    }
    return ctx


def _route_and_bus(ctx: SchoolContext, student_id: uuid.UUID) -> tuple[
        StudentTransportAssignment | None, TransportRoute | None, Bus | None]:
    assignment = ctx.assignments.get(student_id)
    route = ctx.routes.get(assignment.route_id) if assignment else None
    bus = ctx.buses.get(route.bus_id) if route and route.bus_id else None
    return assignment, route, bus


def _student_row(ctx: SchoolContext, student: Student) -> dict:
    links = ctx.parents_by_student.get(student.id, [])
    primary = links[0][1] if links else None
    assignment, route, bus = _route_and_bus(ctx, student.id)
    attendance = ctx.attendance.get(student.id)
    morning = ctx.trips.get((student.id, TripDirection.MORNING.value))
    evening = ctx.trips.get((student.id, TripDirection.EVENING.value))
    transport = ts.transport_status(assignment, attendance, morning, evening)
    return {
        "id": str(student.id),
        "student_code": student.student_code,
        "admission_number": student.admission_number,
        "name": f"{student.first_name} {student.last_name}".strip(),
        "class_name": student.class_name,
        "section": student.section,
        "roll_number": student.roll_number,
        "photo_url": student.photo_url,
        "parent_name": primary.full_name if primary else None,
        "parent_phone": primary.phone if primary else None,
        "parent_names": [parent.full_name for _, parent in links],
        "parent_phones": [parent.phone for _, parent in links if parent.phone],
        "bus_code": bus.bus_code if bus else None,
        "route_code": route.route_code if route else None,
        "attendance_status": attendance.status if attendance else "NOT_MARKED",
        "transport_status": transport,
        "transport_status_label": ts.TRANSPORT_STATUS_LABELS[transport],
        "assigned": assignment is not None,
        "boarded_today": bool(morning and morning.boarded_at),
        "reached_school": bool(morning and morning.dropped_at),
        "dropped_off": bool(evening and evening.dropped_at),
    }


def _matches_filter(row: dict, name: str) -> bool:
    attendance = row["attendance_status"]
    return {
        "present": attendance in ts.PRESENT_STATUSES,
        "absent": attendance == AttendanceStatus.ABSENT.value,
        "late": attendance == AttendanceStatus.LATE.value,
        "on_leave": attendance == AttendanceStatus.ON_LEAVE.value,
        "not_marked": attendance == "NOT_MARKED",
        "boarded": row["boarded_today"],
        "not_boarded": row["assigned"] and not row["boarded_today"],
        "reached_school": row["reached_school"],
        "dropped_off": row["dropped_off"],
        "travelling": row["transport_status"] in ts.TRAVELLING_STATUSES,
        "unassigned": not row["assigned"],
    }[name]


def _matches_query(row: dict, query: str) -> bool:
    haystack = " ".join(str(part) for part in (
        row["name"], row["student_code"], row["admission_number"], row["class_name"], row["section"],
        row["roll_number"] or "", " ".join(row["parent_names"]), row["bus_code"] or "", row["route_code"] or "",
    )).lower()
    phone_digits = " ".join(_digits(phone) for phone in row["parent_phones"])
    for token in query.lower().split():
        token_digits = _digits(token)
        if token in haystack:
            continue
        if len(token_digits) >= 3 and token_digits == token.lstrip("+") and token_digits in phone_digits:
            continue
        return False
    return True


def _summary_counts(rows: list[dict]) -> dict:
    counts = {"total_students": len(rows)}
    for name in SEARCH_FILTERS:
        counts[name] = sum(1 for row in rows if _matches_filter(row, name))
    return counts


@router.get("/students/search", response_model=SuccessResponse[dict], responses=ERROR_RESPONSES,
            summary="Search students by name, ID, admission number, class, section, parent, phone, bus or route")
def search_students(
    request: Request,
    db: DbSession,
    user: AdminUser,
    q: Annotated[str | None, Query(max_length=100)] = None,
    class_name: Annotated[str | None, Query(max_length=20)] = None,
    section: Annotated[str | None, Query(max_length=10)] = None,
    bus_code: Annotated[str | None, Query(max_length=16)] = None,
    route_code: Annotated[str | None, Query(max_length=16)] = None,
    filter: Annotated[Literal[SEARCH_FILTERS] | None, Query()] = None,  # noqa: A002
    sort: Annotated[Literal[tuple(SORT_KEYS)], Query()] = "name",
    order: Annotated[Literal["asc", "desc"], Query()] = "asc",
    page: Annotated[int, Query(ge=1)] = 1,
    size: Annotated[int, Query(ge=1, le=100)] = 25,
) -> dict:
    ctx = _load_context(db, user.school_id)
    all_rows = [_student_row(ctx, student) for student in ctx.students]
    rows = all_rows
    if q and q.strip():
        rows = [row for row in rows if _matches_query(row, q.strip())]
    if class_name:
        rows = [row for row in rows if row["class_name"] == class_name]
    if section:
        rows = [row for row in rows if row["section"] == section]
    if bus_code:
        rows = [row for row in rows if row["bus_code"] == bus_code]
    if route_code:
        rows = [row for row in rows if row["route_code"] == route_code]
    if filter:
        rows = [row for row in rows if _matches_filter(row, filter)]
    rows.sort(key=SORT_KEYS[sort], reverse=order == "desc")

    total = len(rows)
    start = (page - 1) * size
    return ok(request, {
        "items": rows[start:start + size],
        "total": total,
        "page": page,
        "size": size,
        "has_next": start + size < total,
        "today": ctx.today.isoformat(),
        "facets": {
            "classes": sorted({row["class_name"] for row in all_rows}, key=_class_sort),
            "sections": sorted({row["section"] for row in all_rows}),
            "buses": sorted({row["bus_code"] for row in all_rows if row["bus_code"]}),
            "routes": sorted({row["route_code"] for row in all_rows if row["route_code"]}),
        },
    })


@router.get("/students/transport-summary", response_model=SuccessResponse[dict], responses=ERROR_RESPONSES,
            summary="Today's attendance and transport counts for the dashboard")
def transport_summary(request: Request, db: DbSession, user: AdminUser) -> dict:
    ctx = _load_context(db, user.school_id)
    rows = [_student_row(ctx, student) for student in ctx.students]
    return ok(request, {"date": ctx.today.isoformat(), **_summary_counts(rows),
                        "generated_at": datetime.now(UTC).isoformat()})


def _get_student(db: Session, user: User, student_id: UUID) -> Student:
    student = db.get(Student, student_id)
    if student is None or student.school_id != user.school_id or student.deleted_at is not None:
        raise ApiError(404, "STUDENT_NOT_FOUND", "Student not found")
    return student


def _parent_payload(mapping: StudentParentMapping, parent: Parent) -> dict:
    address = parent.address or ", ".join(p for p in (parent.address_line, parent.city, parent.state, parent.pincode) if p)
    return {
        "id": str(parent.id),
        "full_name": parent.full_name,
        "relationship_type": mapping.relationship_type,
        "is_primary": mapping.is_primary,
        "phone": parent.phone,
        "email": parent.email,
        "address": address or None,
        "city": parent.city,
        "state": parent.state,
        "pincode": parent.pincode,
        "latitude": parent.latitude,
        "longitude": parent.longitude,
    }


def _parent_summary(parents: list[dict]) -> dict:
    def first(relation: set[str]) -> dict | None:
        return next((p for p in parents if p["relationship_type"] in relation), None)

    father = first({"FATHER"})
    mother = first({"MOTHER"})
    guardian = first({"GUARDIAN", "LEGAL_GUARDIAN"})
    primary = next((p for p in parents if p["is_primary"]), parents[0] if parents else None)
    emergency = primary if primary and primary.get("phone") else next((p for p in parents if p.get("phone")), None)
    return {
        "father_name": father["full_name"] if father else None,
        "father_phone": father["phone"] if father else None,
        "mother_name": mother["full_name"] if mother else None,
        "mother_phone": mother["phone"] if mother else None,
        "guardian_name": guardian["full_name"] if guardian else None,
        "guardian_phone": guardian["phone"] if guardian else None,
        "emergency_contact_name": emergency["full_name"] if emergency else None,
        "emergency_contact_phone": emergency["phone"] if emergency else None,
        "parent_email": primary["email"] if primary else None,
        "residential_address": primary["address"] if primary else None,
    }


def _time_text(value: time | None) -> str | None:
    return value.strftime("%H:%M") if value else None


def _live_tracking(db: Session, ctx: SchoolContext, student: Student, assignment, route, bus,
                   morning: StudentTrip | None, evening: StudentTrip | None) -> dict:
    active_trip = evening if evening and evening.boarded_at else morning
    boarded_bus = ctx.buses.get(active_trip.bus_id) if active_trip and active_trip.bus_id else None
    tracked_bus = boarded_bus or bus
    result = {
        "available": False,
        "reason": None,
        "bus_code": tracked_bus.bus_code if tracked_bus else None,
        "bus_registration": tracked_bus.registration_number if tracked_bus else None,
        "student_boarded": bool(active_trip and active_trip.boarded_at and not active_trip.dropped_at),
        "boarded_bus_code": boarded_bus.bus_code if boarded_bus else None,
        "boarded_assigned_bus": None if not boarded_bus or not bus else boarded_bus.id == bus.id,
        "location": None, "speed_kmh": None, "heading": None, "gps_timestamp": None,
        "source": None, "is_simulated": False, "is_stale": False,
        "next_stop": None, "distance_km": None, "eta_minutes": None, "eta_basis": None,
    }
    if tracked_bus is None:
        result["reason"] = "No bus is assigned to this student."
        return result
    gps = ts.latest_gps(db, student.school_id, tracked_bus.id)
    if gps is None:
        result["reason"] = "GPS data unavailable: no location has been received from this bus."
        return result

    gps_at = ts.as_utc(gps.gps_timestamp)
    result.update({
        "available": True,
        "location": {"latitude": gps.latitude, "longitude": gps.longitude},
        "speed_kmh": gps.speed_kmh,
        "heading": gps.heading,
        "gps_timestamp": ts.iso_utc(gps_at),
        "source": gps.source,
        "is_simulated": gps.source != "DEVICE",
        "is_stale": datetime.now(UTC) - gps_at > ts.GPS_STALE_AFTER,
    })

    next_stop = None
    if assignment is not None:
        if morning is None or not morning.boarded_at:
            next_stop = ("Pickup: " + (assignment.stop_name or assignment.pickup_location or "student stop"),
                         assignment.pickup_latitude, assignment.pickup_longitude)
        elif evening and evening.boarded_at and not evening.dropped_at:
            next_stop = ("Drop: " + (assignment.stop_name or assignment.drop_location or "student stop"),
                         assignment.drop_latitude, assignment.drop_longitude)
    if next_stop:
        name, lat, lng = next_stop
        result["next_stop"] = {"name": name, "latitude": lat, "longitude": lng}
        if lat is not None and lng is not None and not result["is_stale"]:
            distance = ts.haversine_km(gps.latitude, gps.longitude, lat, lng)
            speed = gps.speed_kmh if gps.speed_kmh and gps.speed_kmh >= 5 else None
            result["distance_km"] = round(distance, 2)
            if speed:
                result["eta_minutes"] = max(1, round(distance / speed * 60))
                result["eta_basis"] = "Straight-line distance at the bus's last reported speed"
    return result


@router.get("/students/{student_id}/profile", response_model=SuccessResponse[dict], responses=ERROR_RESPONSES,
            summary="Complete student profile: personal, parents, transport, attendance, today's trips, live bus")
def student_profile(request: Request, student_id: UUID, db: DbSession, user: AdminUser) -> dict:
    student = _get_student(db, user, student_id)
    ctx = _load_context(db, user.school_id)
    assignment, route, bus = _route_and_bus(ctx, student.id)
    driver = ctx.drivers.get(route.driver_id) if route and route.driver_id else None
    attendance = ctx.attendance.get(student.id)
    morning = ctx.trips.get((student.id, TripDirection.MORNING.value))
    evening = ctx.trips.get((student.id, TripDirection.EVENING.value))
    transport = ts.transport_status(assignment, attendance, morning, evening)
    parents = [_parent_payload(mapping, parent) for mapping, parent in ctx.parents_by_student.get(student.id, [])]

    route_stops = []
    if route is not None:
        for other in ctx.assignments.values():
            if other.route_id == route.id and other.pickup_latitude is not None and other.pickup_longitude is not None:
                route_stops.append({
                    "stop_name": other.stop_name or "Stop",
                    "latitude": other.pickup_latitude,
                    "longitude": other.pickup_longitude,
                    "pickup_time": _time_text(other.pickup_time),
                    "is_this_student": other.student_id == student.id,
                })
        route_stops.sort(key=lambda stop: stop["pickup_time"] or "99:99")

    last_travel = db.scalar(
        select(func.max(StudentTrip.trip_date)).where(StudentTrip.student_id == student.id,
                                                      StudentTrip.boarded_at.is_not(None))
    )
    trip_maps = (ctx.buses, ctx.routes)
    return ok(request, {
        "today": ctx.today.isoformat(),
        "timezone": ctx.school.timezone if ctx.school else "UTC",
        "personal": {
            "id": str(student.id),
            "student_code": student.student_code,
            "admission_number": student.admission_number,
            "first_name": student.first_name,
            "last_name": student.last_name,
            "name": f"{student.first_name} {student.last_name}".strip(),
            "photo_url": student.photo_url,
            "date_of_birth": student.date_of_birth.isoformat() if student.date_of_birth else None,
            "gender": student.gender,
            "class_name": student.class_name,
            "section": student.section,
            "roll_number": student.roll_number,
            "school_name": ctx.school.name if ctx.school else None,
            "status": "ACTIVE" if student.is_active else "INACTIVE",
        },
        "parents": parents,
        "parent_summary": _parent_summary(parents),
        "transport": {
            "assignment": None if assignment is None else {
                "route_id": str(assignment.route_id),
                "stop_name": assignment.stop_name,
                "pickup_location": assignment.pickup_location,
                "pickup_point": ts._point(assignment.pickup_latitude, assignment.pickup_longitude),
                "pickup_time": _time_text(assignment.pickup_time),
                "drop_location": assignment.drop_location,
                "drop_point": ts._point(assignment.drop_latitude, assignment.drop_longitude),
                "drop_time": _time_text(assignment.drop_time),
            },
            "route": None if route is None else {
                "id": str(route.id),
                "route_code": route.route_code,
                "name": route.name,
                "attendant_name": route.attendant_name,
                "attendant_phone": route.attendant_phone,
                "morning_start_time": _time_text(route.morning_start_time),
                "school_arrival_time": _time_text(route.school_arrival_time),
                "evening_departure_time": _time_text(route.evening_departure_time),
            },
            "bus": None if bus is None else {
                "id": str(bus.id), "bus_code": bus.bus_code, "registration_number": bus.registration_number,
                "status": bus.status, "seating_capacity": bus.seating_capacity,
            },
            "driver": None if driver is None else {"full_name": driver.full_name, "phone": driver.phone,
                                                   "employee_code": driver.employee_code},
            "route_stops": route_stops,
        },
        "attendance_today": ts.serialize_attendance(attendance, ctx.today),
        "trips_today": {
            "morning": ts.serialize_trip(morning, ctx.today, *trip_maps) if morning else None,
            "evening": ts.serialize_trip(evening, ctx.today, *trip_maps) if evening else None,
        },
        "transport_status": transport,
        "transport_status_label": ts.TRANSPORT_STATUS_LABELS[transport],
        "live": _live_tracking(db, ctx, student, assignment, route, bus, morning, evening),
        "last_travel_date": last_travel.isoformat() if last_travel else None,
        "sensor_activity": _sensor_activity(db, ctx, student, attendance, morning, evening),
    })


def _sensor_activity(db: Session, ctx: SchoolContext, student: Student, attendance: StudentAttendance | None,
                     morning: StudentTrip | None, evening: StudentTrip | None) -> dict:
    """Today's RFID + IR derived transportation activity (actual vs assigned bus, verification states)."""
    presences = db.scalars(select(StudentBusPresence).where(
        StudentBusPresence.student_id == student.id, StudentBusPresence.trip_date == ctx.today)
        .order_by(StudentBusPresence.updated_at.desc())).all()
    sessions = {s.id: s for s in db.scalars(select(BusTripSession).where(
        BusTripSession.id.in_([p.session_id for p in presences] or [uuid.uuid4()])))}
    latest = presences[0] if presences else None
    current = presence_status(latest, sessions.get(latest.session_id) if latest else None)

    def trip_view(trip: StudentTrip | None, direction: str) -> dict:
        presence = next((p for p in presences if p.direction == direction), None)
        bus = ctx.buses.get(trip.bus_id) if trip and trip.bus_id else (ctx.buses.get(presence.bus_id) if presence else None)
        assigned = ctx.buses.get(presence.assigned_bus_id) if presence and presence.assigned_bus_id else None
        return {
            "actual_bus": bus.bus_code if bus else None,
            "assigned_bus": assigned.bus_code if assigned else None,
            "is_unexpected_bus": bool((trip and trip.is_unexpected_bus) or (presence and presence.is_unexpected_bus)),
            "boarding_location": ts._point(trip.boarding_latitude, trip.boarding_longitude) if trip else
            (ts._point(presence.entry_latitude, presence.entry_longitude) if presence else None),
            "boarding_time": ts.iso_utc(trip.boarded_at) if trip and trip.boarded_at else
            (ts.iso_utc(presence.last_entry_at) if presence else None),
            "boarding_verification": (trip.boarding_verification if trip and trip.boarding_verification else
                                      ("CANCELLED" if presence and presence.state == PresenceState.BOARDING_CANCELLED.value
                                       else "PENDING" if presence else None)),
            "drop_location": ts._point(trip.drop_latitude, trip.drop_longitude) if trip and trip.dropped_at else
            (ts._point(presence.exit_latitude, presence.exit_longitude) if presence and presence.last_exit_at else None),
            "drop_time": ts.iso_utc(trip.dropped_at) if trip and trip.dropped_at else None,
            "drop_verification": trip.drop_verification if trip else None,
            "status": presence_status(presence, sessions.get(presence.session_id) if presence else None),
            "entry_count": presence.entry_count if presence else 0,
            "cancelled_count": presence.cancelled_count if presence else 0,
            "is_simulated": bool(presence and presence.is_simulated),
            "note": presence.note if presence else None,
        }

    morning_view = trip_view(morning, TripDirection.MORNING.value)
    evening_view = trip_view(evening, TripDirection.EVENING.value)
    events = db.scalars(select(SensorEvent).where(
        SensorEvent.student_id == student.id,
        SensorEvent.sensor_timestamp >= datetime.combine(ctx.today, time.min, tzinfo=ts.school_zone(ctx.school))
        .astimezone(UTC)).order_by(SensorEvent.sensor_timestamp.desc()).limit(60)).all()
    confirmed = {"CONFIRMED", "MANUAL"}
    boarding = ("CONFIRMED" if any(trip and trip.boarding_verification in confirmed for trip in (morning, evening))
                else "PENDING" if latest and latest.state in {PresenceState.BOARDING_PENDING.value,
                                                              PresenceState.SENSOR_VERIFICATION_REQUIRED.value}
                else "NOT_BOARDED")
    return {
        "current_status": current,
        "current_status_label": PRESENCE_STATUS_LABELS.get(current, current),
        "morning": morning_view,
        "evening": evening_view,
        "checks": {
            "school_attendance": attendance.status if attendance else "NOT_MARKED",
            "bus_boarding": boarding,
            "school_arrival": "CONFIRMED" if attendance and attendance.status in ts.PRESENT_STATUSES else "PENDING",
            "home_drop": "CONFIRMED" if evening and evening.drop_verification in {"CONFIRMED", "MANUAL"} else "PENDING",
        },
        "events": [{
            "time": ts.iso_utc(e.sensor_timestamp), "event_type": e.event_type, "status": e.processing_status,
            "bus_code": ctx.buses[e.bus_id].bus_code if e.bus_id in ctx.buses else None, "source": e.source,
            "is_simulated": e.is_simulated, "is_late_sync": e.is_late_sync, "details": e.details,
        } for e in events],
    }


@router.get("/students/{student_id}/trips", response_model=SuccessResponse[dict], responses=ERROR_RESPONSES,
            summary="Paginated travel history for a student with date, bus, direction and exception filters")
def student_trips(
    request: Request,
    student_id: UUID,
    db: DbSession,
    user: AdminUser,
    date_from: date | None = None,
    date_to: date | None = None,
    bus_code: Annotated[str | None, Query(max_length=16)] = None,
    direction: Literal["MORNING", "EVENING"] | None = None,
    exception: Literal["missed_boarding", "missing_drop_confirmation"] | None = None,
    page: Annotated[int, Query(ge=1)] = 1,
    size: Annotated[int, Query(ge=1, le=100)] = 20,
) -> dict:
    student = _get_student(db, user, student_id)
    if date_from and date_to and date_from > date_to:
        raise ApiError(422, "INVALID_DATE_RANGE", "'From' date must be on or before the 'To' date")
    school = db.get(School, user.school_id)
    today = ts.school_today(school)
    buses = {row.id: row for row in db.scalars(select(Bus).where(Bus.school_id == user.school_id))}
    routes = {row.id: row for row in db.scalars(select(TransportRoute).where(TransportRoute.school_id == user.school_id))}

    query = select(StudentTrip).where(StudentTrip.student_id == student.id, StudentTrip.school_id == user.school_id)
    all_bus_ids = {bus_id for bus_id in db.scalars(
        select(StudentTrip.bus_id).where(StudentTrip.student_id == student.id).distinct()) if bus_id}
    if date_from:
        query = query.where(StudentTrip.trip_date >= date_from)
    if date_to:
        query = query.where(StudentTrip.trip_date <= date_to)
    if direction:
        query = query.where(StudentTrip.direction == direction)
    if bus_code:
        bus_ids = [bus.id for bus in buses.values() if bus.bus_code == bus_code]
        query = query.where(StudentTrip.bus_id.in_(bus_ids or [uuid.uuid4()]))
    rows = db.scalars(query.order_by(StudentTrip.trip_date.desc(), StudentTrip.direction.desc())).all()
    items = [ts.serialize_trip(trip, today, buses, routes) for trip in rows]
    if exception:
        items = [item for item in items if item[exception]]

    total = len(items)
    start = (page - 1) * size
    return ok(request, {
        "items": items[start:start + size],
        "total": total,
        "page": page,
        "size": size,
        "has_next": start + size < total,
        "today": today.isoformat(),
        "timezone": school.timezone if school else "UTC",
        "bus_codes": sorted(buses[bus_id].bus_code for bus_id in all_bus_ids if bus_id in buses),
        "exceptions": {
            "missed_boarding": sum(1 for item in items if item["missed_boarding"]),
            "missing_drop_confirmation": sum(1 for item in items if item["missing_drop_confirmation"]),
        },
    })


class AttendanceRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    status: Literal["PRESENT", "ABSENT", "LATE", "ON_LEAVE"]
    attendance_date: date | None = None
    arrival_time: time | None = None
    remarks: str | None = Field(default=None, max_length=300)

    @model_validator(mode="after")
    def _arrival_only_when_attending(self) -> "AttendanceRequest":
        if self.arrival_time is not None and self.status not in ts.PRESENT_STATUSES:
            raise ValueError("Arrival time can only be set for PRESENT or LATE")
        return self


@router.put("/students/{student_id}/attendance", response_model=SuccessResponse[dict], responses=ERROR_RESPONSES,
            summary="Mark or correct a student's school attendance for a day (independent of bus boarding)")
def mark_attendance(request: Request, student_id: UUID, body: AttendanceRequest, db: DbSession, user: AdminUser) -> dict:
    student = _get_student(db, user, student_id)
    school = db.get(School, user.school_id)
    today = ts.school_today(school)
    day = body.attendance_date or today
    if day > today:
        raise ApiError(422, "ATTENDANCE_IN_FUTURE", "Attendance cannot be marked for a future date")
    record = db.scalars(select(StudentAttendance).where(StudentAttendance.student_id == student.id,
                                                        StudentAttendance.attendance_date == day)).first()
    if record is None:
        record = StudentAttendance(school_id=user.school_id, student_id=student.id, attendance_date=day,
                                   status=body.status, marked_at=datetime.now(UTC))
        db.add(record)
    record.status = body.status
    record.marked_at = datetime.now(UTC)
    record.arrival_time = ts.local_datetime(school, day, body.arrival_time)
    record.source = "MANUAL"
    record.marked_by_user_id = user.id
    record.remarks = body.remarks
    db.commit()
    db.refresh(record)
    return ok(request, ts.serialize_attendance(record, today), "Attendance saved")


class TransportAssignmentRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    route_id: UUID
    stop_name: str | None = Field(default=None, max_length=200)
    pickup_location: str | None = Field(default=None, max_length=300)
    pickup_latitude: float | None = Field(default=None, ge=-90, le=90)
    pickup_longitude: float | None = Field(default=None, ge=-180, le=180)
    pickup_time: time | None = None
    drop_location: str | None = Field(default=None, max_length=300)
    drop_latitude: float | None = Field(default=None, ge=-90, le=90)
    drop_longitude: float | None = Field(default=None, ge=-180, le=180)
    drop_time: time | None = None


@router.put("/students/{student_id}/transport-assignment", response_model=SuccessResponse[dict],
            responses=ERROR_RESPONSES,
            summary="Assign a student to a route; pickup/drop default to the primary parent's address")
def assign_transport(request: Request, student_id: UUID, body: TransportAssignmentRequest, db: DbSession,
                     user: AdminUser) -> dict:
    student = _get_student(db, user, student_id)
    route = db.get(TransportRoute, body.route_id)
    if route is None or route.school_id != user.school_id or route.deleted_at is not None:
        raise ApiError(404, "ROUTE_NOT_FOUND", "Route not found")

    primary = db.execute(
        select(Parent).join(StudentParentMapping, StudentParentMapping.parent_id == Parent.id)
        .where(StudentParentMapping.student_id == student.id, Parent.deleted_at.is_(None))
        .order_by(StudentParentMapping.is_primary.desc())
        .limit(1)
    ).scalars().first()
    home = primary.address if primary else None
    home_lat = primary.latitude if primary else None
    home_lng = primary.longitude if primary else None

    assignment = db.scalars(select(StudentTransportAssignment)
                            .where(StudentTransportAssignment.student_id == student.id)).first()
    if assignment is None:
        assignment = StudentTransportAssignment(school_id=user.school_id, student_id=student.id, route_id=route.id)
        db.add(assignment)
    assignment.route_id = route.id
    assignment.stop_name = body.stop_name
    assignment.pickup_location = body.pickup_location or home
    assignment.pickup_latitude = body.pickup_latitude if body.pickup_latitude is not None else home_lat
    assignment.pickup_longitude = body.pickup_longitude if body.pickup_longitude is not None else home_lng
    assignment.pickup_time = body.pickup_time
    assignment.drop_location = body.drop_location or assignment.pickup_location
    assignment.drop_latitude = body.drop_latitude if body.drop_latitude is not None else assignment.pickup_latitude
    assignment.drop_longitude = body.drop_longitude if body.drop_longitude is not None else assignment.pickup_longitude
    assignment.drop_time = body.drop_time
    db.commit()
    return ok(request, {"student_id": str(student.id), "route_id": str(route.id), "route_code": route.route_code},
              "Transport assignment saved")


@router.delete("/students/{student_id}/transport-assignment", response_model=SuccessResponse[dict],
               responses=ERROR_RESPONSES, summary="Remove a student's route assignment")
def remove_transport(request: Request, student_id: UUID, db: DbSession, user: AdminUser) -> dict:
    student = _get_student(db, user, student_id)
    assignment = db.scalars(select(StudentTransportAssignment)
                            .where(StudentTransportAssignment.student_id == student.id)).first()
    if assignment is not None:
        db.delete(assignment)
        db.commit()
    return ok(request, {"student_id": str(student.id)}, "Transport assignment removed")


class HandoverRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    handover_to: str = Field(min_length=2, max_length=200)


@router.post("/students/{student_id}/trips/{trip_id}/handover", response_model=SuccessResponse[dict],
             responses=ERROR_RESPONSES, summary="Confirm the parent/guardian handover for an evening drop")
def confirm_handover(request: Request, student_id: UUID, trip_id: UUID, body: HandoverRequest, db: DbSession,
                     user: AdminUser) -> dict:
    student = _get_student(db, user, student_id)
    trip = db.get(StudentTrip, trip_id)
    if trip is None or trip.student_id != student.id:
        raise ApiError(404, "TRIP_NOT_FOUND", "Trip not found")
    if trip.direction != TripDirection.EVENING.value or trip.dropped_at is None:
        raise ApiError(409, "HANDOVER_NOT_ALLOWED", "Handover can only be confirmed after an evening drop")
    trip.handover_confirmed = True
    trip.handover_to = body.handover_to
    trip.handover_at = datetime.now(UTC)
    db.commit()
    school = db.get(School, user.school_id)
    buses = {row.id: row for row in db.scalars(select(Bus).where(Bus.school_id == user.school_id))}
    routes = {row.id: row for row in db.scalars(select(TransportRoute).where(TransportRoute.school_id == user.school_id))}
    return ok(request, ts.serialize_trip(trip, ts.school_today(school), buses, routes), "Handover confirmed")


class RouteCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    route_code: str = Field(min_length=1, max_length=16)
    name: str = Field(min_length=2, max_length=120)
    bus_id: UUID | None = None
    driver_id: UUID | None = None
    attendant_name: str | None = Field(default=None, max_length=200)
    attendant_phone: str | None = Field(default=None, max_length=32)
    morning_start_time: time | None = None
    school_arrival_time: time | None = None
    evening_departure_time: time | None = None


def _serialize_route(route: TransportRoute, buses: dict, drivers: dict, student_count: int) -> dict:
    bus = buses.get(route.bus_id) if route.bus_id else None
    driver = drivers.get(route.driver_id) if route.driver_id else None
    return {
        "id": str(route.id),
        "route_code": route.route_code,
        "name": route.name,
        "bus_id": str(route.bus_id) if route.bus_id else None,
        "bus_code": bus.bus_code if bus else None,
        "driver_id": str(route.driver_id) if route.driver_id else None,
        "driver_name": driver.full_name if driver else None,
        "attendant_name": route.attendant_name,
        "morning_start_time": _time_text(route.morning_start_time),
        "school_arrival_time": _time_text(route.school_arrival_time),
        "evening_departure_time": _time_text(route.evening_departure_time),
        "student_count": student_count,
    }


@router.get("/transport-routes", response_model=SuccessResponse[dict], responses=ERROR_RESPONSES,
            summary="List transport routes with their bus, driver and assigned student count")
def list_routes(request: Request, db: DbSession, user: AdminUser) -> dict:
    routes = db.scalars(select(TransportRoute).where(TransportRoute.school_id == user.school_id,
                                                     TransportRoute.deleted_at.is_(None))
                        .order_by(TransportRoute.route_code)).all()
    buses = {row.id: row for row in db.scalars(select(Bus).where(Bus.school_id == user.school_id))}
    drivers = {row.id: row for row in db.scalars(select(Driver).where(Driver.school_id == user.school_id))}
    counts = dict(db.execute(
        select(StudentTransportAssignment.route_id, func.count())
        .where(StudentTransportAssignment.school_id == user.school_id)
        .group_by(StudentTransportAssignment.route_id)
    ).all())
    items = [_serialize_route(route, buses, drivers, counts.get(route.id, 0)) for route in routes]
    return ok(request, {"items": items, "total": len(items)})


@router.post("/transport-routes", status_code=status.HTTP_201_CREATED, response_model=SuccessResponse[dict],
             responses=ERROR_RESPONSES, summary="Create a transport route")
def create_route(request: Request, body: RouteCreateRequest, db: DbSession, user: AdminUser) -> dict:
    for model, value, label in ((Bus, body.bus_id, "Bus"), (Driver, body.driver_id, "Driver")):
        if value is not None:
            row = db.get(model, value)
            if row is None or row.school_id != user.school_id:
                raise ApiError(404, f"{label.upper()}_NOT_FOUND", f"{label} not found")
    exists = db.scalars(select(TransportRoute).where(TransportRoute.school_id == user.school_id,
                                                     TransportRoute.route_code == body.route_code)).first()
    if exists is not None:
        raise ApiError(409, "ROUTE_CODE_EXISTS", f"Route {body.route_code} already exists")
    route = TransportRoute(school_id=user.school_id, **body.model_dump())
    db.add(route)
    db.commit()
    buses = {row.id: row for row in db.scalars(select(Bus).where(Bus.school_id == user.school_id))}
    drivers = {row.id: row for row in db.scalars(select(Driver).where(Driver.school_id == user.school_id))}
    return ok(request, _serialize_route(route, buses, drivers, 0), "Route created")
