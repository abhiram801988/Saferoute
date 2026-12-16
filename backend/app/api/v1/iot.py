"""IoT device ingestion (RFID / IR / GPS / ignition) and the admin Transport Monitoring APIs."""

import csv
import hashlib
import hmac
import io
import re
import secrets
import uuid
from datetime import UTC, date, datetime, timedelta
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Header, Query, Request, status
from fastapi.responses import Response
from pydantic import BaseModel, ConfigDict, Field, model_validator
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.core.deps import DbSession, require_roles
from app.core.errors import ApiError
from app.core.responses import ERROR_RESPONSES, SuccessResponse, ok
from app.models import (
    Bus,
    BusDevice,
    BusTripSession,
    PresenceState,
    RoleName,
    School,
    SensorEvent,
    Student,
    StudentBusPresence,
    StudentTransportAssignment,
    StudentTrip,
    TransportException,
    TransportRoute,
    TripStatus,
    User,
)
from app.services import audit_service, iot_simulator
from app.services import transport_service as ts
from app.services.sensor_processor import (
    DEFAULT_RULES,
    EXCEPTION_TITLES,
    PRESENCE_STATUS_LABELS,
    IncomingEvent,
    SensorProcessor,
    get_rules,
    presence_status,
    rules_payload,
)

router = APIRouter(tags=["Transport monitoring"])
AdminUser = Annotated[User, Depends(require_roles(RoleName.SCHOOL_ADMIN, RoleName.TRANSPORT_MANAGER))]
SchoolAdmin = Annotated[User, Depends(require_roles(RoleName.SCHOOL_ADMIN))]


def _hash_key(key: str) -> str:
    return hashlib.sha256(key.encode()).hexdigest()


# --------------------------------------------------------------------------- device ingestion
class DeviceEvent(BaseModel):
    model_config = ConfigDict(extra="forbid")

    event_id: str = Field(min_length=4, max_length=80, pattern=r"^[A-Za-z0-9._:\-]+$",
                          description="Device-generated unique ID; resending the same ID is ignored (idempotent)")
    event_type: Literal["RFID", "IR", "GPS", "IGNITION", "HEARTBEAT", "SENSOR_ERROR"]
    timestamp: datetime = Field(description="Sensor time with timezone (ISO 8601)")
    tag_id: str | None = Field(default=None, min_length=2, max_length=128)
    direction: Literal["ENTRY", "EXIT"] | None = None
    latitude: float | None = Field(default=None, ge=-90, le=90)
    longitude: float | None = Field(default=None, ge=-180, le=180)
    speed_kmh: float | None = Field(default=None, ge=0, le=200)
    ignition_on: bool | None = None
    error_code: str | None = Field(default=None, max_length=40)
    message: str | None = Field(default=None, max_length=200)

    @model_validator(mode="after")
    def _shape(self) -> "DeviceEvent":
        if self.timestamp.tzinfo is None:
            raise ValueError("timestamp must include a timezone offset")
        if self.event_type == "RFID" and not self.tag_id:
            raise ValueError("RFID events require tag_id")
        if self.event_type == "IR" and self.direction is None:
            raise ValueError("IR events require direction ENTRY or EXIT")
        if self.event_type == "IGNITION" and self.ignition_on is None:
            raise ValueError("IGNITION events require ignition_on")
        if (self.latitude is None) != (self.longitude is None):
            raise ValueError("latitude and longitude must be sent together")
        return self


class DeviceBatch(BaseModel):
    model_config = ConfigDict(extra="forbid")

    events: list[DeviceEvent] = Field(min_length=1, max_length=500)
    firmware_version: str | None = Field(default=None, max_length=32)


def authenticate_device(db: DbSession, x_device_id: Annotated[str, Header(max_length=64)],
                        x_device_key: Annotated[str, Header(max_length=128)]) -> BusDevice:
    device = db.scalars(select(BusDevice).where(BusDevice.device_code == x_device_id,
                                                BusDevice.deleted_at.is_(None))).first()
    if device is None or not device.is_active or not hmac.compare_digest(device.api_key_hash, _hash_key(x_device_key)):
        raise ApiError(401, "DEVICE_UNAUTHORIZED", "Unknown device or invalid device key")
    return device


@router.post("/iot/events", response_model=SuccessResponse[dict], responses=ERROR_RESPONSES,
             summary="Bus IoT device: submit RFID / IR / GPS / ignition / heartbeat events (live or offline batch)")
def ingest_events(request: Request, body: DeviceBatch, db: DbSession,
                  device: Annotated[BusDevice, Depends(authenticate_device)]) -> dict:
    bus = db.get(Bus, device.bus_id)
    if bus is None or bus.deleted_at is not None:
        raise ApiError(409, "DEVICE_BUS_INACTIVE", "This device is mapped to an inactive bus")
    if body.firmware_version:
        device.firmware_version = body.firmware_version
    events = [IncomingEvent(event_uid=e.event_id, event_type=e.event_type, timestamp=e.timestamp, tag_id=e.tag_id,
                            direction=e.direction, latitude=e.latitude, longitude=e.longitude, speed_kmh=e.speed_kmh,
                            ignition_on=e.ignition_on, error_code=e.error_code, message=e.message) for e in body.events]
    results = SensorProcessor(db, device.school_id).ingest(bus, events, device=device, source="DEVICE",
                                                           is_simulated=device.is_simulator)
    db.commit()
    accepted = sum(1 for r in results if r["status"] not in {"DUPLICATE"} and not r["status"].startswith("REJECTED"))
    return ok(request, {"device_id": device.device_code, "bus_code": bus.bus_code, "received": len(results),
                        "accepted": accepted, "results": results}, "Events processed")


# --------------------------------------------------------------------------- device administration
class DeviceCreate(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    bus_id: UUID
    device_code: str = Field(min_length=3, max_length=64, pattern=r"^[A-Za-z0-9._\-]+$")
    is_simulator: bool = False


def _device_payload(device: BusDevice, bus: Bus | None, offline_minutes: int, now: datetime) -> dict:
    seen = ts.as_utc(device.last_seen_at)
    health = "NEVER_SEEN" if seen is None else ("ONLINE" if now - seen <= timedelta(minutes=offline_minutes) else "OFFLINE")
    return {
        "id": str(device.id), "device_code": device.device_code, "bus_id": str(device.bus_id),
        "bus_code": bus.bus_code if bus else None, "is_simulator": device.is_simulator, "is_active": device.is_active,
        "health": health, "firmware_version": device.firmware_version, "last_seen_at": ts.iso_utc(seen),
        "last_event_at": ts.iso_utc(device.last_event_at), "last_gps_at": ts.iso_utc(device.last_gps_at),
        "last_ignition_on": device.last_ignition_on, "last_error": device.last_error,
    }


@router.get("/iot/devices", response_model=SuccessResponse[dict], responses=ERROR_RESPONSES,
            summary="List bus IoT devices with health status")
def list_devices(request: Request, db: DbSession, user: AdminUser) -> dict:
    rules = get_rules(db, user.school_id)
    now = datetime.now(UTC)
    buses = {bus.id: bus for bus in db.scalars(select(Bus).where(Bus.school_id == user.school_id))}
    devices = db.scalars(select(BusDevice).where(BusDevice.school_id == user.school_id, BusDevice.deleted_at.is_(None))
                         .order_by(BusDevice.device_code)).all()
    items = [_device_payload(d, buses.get(d.bus_id), rules.device_offline_minutes, now) for d in devices]
    db.commit()
    return ok(request, {"items": items, "total": len(items),
                        "buses_without_device": sorted(b.bus_code for b in buses.values()
                                                       if b.id not in {d.bus_id for d in devices if not d.is_simulator}
                                                       and b.deleted_at is None)})


@router.post("/iot/devices", status_code=status.HTTP_201_CREATED, response_model=SuccessResponse[dict],
             responses=ERROR_RESPONSES, summary="Register a bus device; the API key is shown only once")
def register_device(request: Request, body: DeviceCreate, db: DbSession, user: SchoolAdmin) -> dict:
    bus = db.get(Bus, body.bus_id)
    if bus is None or bus.school_id != user.school_id:
        raise ApiError(404, "BUS_NOT_FOUND", "Bus not found")
    if db.scalars(select(BusDevice.id).where(BusDevice.device_code == body.device_code)).first():
        raise ApiError(409, "DEVICE_EXISTS", "A device with this ID is already registered")
    key = secrets.token_urlsafe(32)
    device = BusDevice(school_id=user.school_id, bus_id=bus.id, device_code=body.device_code,
                       api_key_hash=_hash_key(key), is_simulator=body.is_simulator)
    db.add(device)
    db.flush()
    audit_service.record(db, action="iot.device.register", outcome="SUCCESS", request=request, school_id=user.school_id,
                         actor_user_id=user.id, entity_type="bus_device", entity_id=str(device.id),
                         details={"device_code": device.device_code, "bus_code": bus.bus_code})
    db.commit()
    payload = _device_payload(device, bus, get_rules(db, user.school_id).device_offline_minutes, datetime.now(UTC))
    db.commit()
    return ok(request, {**payload, "api_key": key}, "Device registered. Store the API key now; it is not shown again.")


@router.post("/iot/devices/{device_id}/rotate-key", response_model=SuccessResponse[dict], responses=ERROR_RESPONSES,
             summary="Issue a new API key for a device (the old key stops working)")
def rotate_device_key(request: Request, device_id: UUID, db: DbSession, user: SchoolAdmin) -> dict:
    device = db.get(BusDevice, device_id)
    if device is None or device.school_id != user.school_id:
        raise ApiError(404, "DEVICE_NOT_FOUND", "Device not found")
    key = secrets.token_urlsafe(32)
    device.api_key_hash = _hash_key(key)
    audit_service.record(db, action="iot.device.rotate_key", outcome="SUCCESS", request=request, school_id=user.school_id,
                         actor_user_id=user.id, entity_type="bus_device", entity_id=str(device.id))
    db.commit()
    return ok(request, {"device_code": device.device_code, "api_key": key}, "New key issued")


@router.delete("/iot/devices/{device_id}", response_model=SuccessResponse[dict], responses=ERROR_RESPONSES,
               summary="Deactivate a device")
def deactivate_device(request: Request, device_id: UUID, db: DbSession, user: SchoolAdmin) -> dict:
    device = db.get(BusDevice, device_id)
    if device is None or device.school_id != user.school_id:
        raise ApiError(404, "DEVICE_NOT_FOUND", "Device not found")
    device.is_active = False
    device.deleted_at = datetime.now(UTC)
    audit_service.record(db, action="iot.device.deactivate", outcome="SUCCESS", request=request,
                         school_id=user.school_id, actor_user_id=user.id, entity_type="bus_device",
                         entity_id=str(device.id))
    db.commit()
    return ok(request, {"id": str(device.id)}, "Device deactivated")


# --------------------------------------------------------------------------- monitoring helpers
def _day(db: Session, school_id: uuid.UUID, value: date | None) -> tuple[School, date]:
    school = db.get(School, school_id)
    return school, value or ts.school_today(school)


def _day_bounds(school: School, day: date) -> tuple[datetime, datetime]:
    zone = ts.school_zone(school)
    start = datetime.combine(day, datetime.min.time(), tzinfo=zone).astimezone(UTC)
    return start, start + timedelta(days=1)


def _names(db: Session, school_id: uuid.UUID) -> tuple[dict, dict, dict]:
    students = {s.id: s for s in db.scalars(select(Student).where(Student.school_id == school_id))}
    buses = {b.id: b for b in db.scalars(select(Bus).where(Bus.school_id == school_id))}
    assigned = {}
    for assignment, route in db.execute(
            select(StudentTransportAssignment, TransportRoute)
            .join(TransportRoute, TransportRoute.id == StudentTransportAssignment.route_id)
            .where(StudentTransportAssignment.school_id == school_id)).all():
        assigned[assignment.student_id] = route
    return students, buses, assigned


def _student_name(student: Student | None) -> str | None:
    return f"{student.first_name} {student.last_name}".strip() if student else None


def _sweep(db: Session, school_id: uuid.UUID) -> None:
    SensorProcessor(db, school_id).sweep_school()
    db.commit()


@router.get("/monitoring/summary", response_model=SuccessResponse[dict], responses=ERROR_RESPONSES,
            summary="Sensor-verified transport counts for a day (dashboard cards)")
def monitoring_summary(request: Request, db: DbSession, user: AdminUser, day: date | None = None) -> dict:
    _sweep(db, user.school_id)
    school, day = _day(db, user.school_id, day)
    start, end = _day_bounds(school, day)
    presences = db.scalars(select(StudentBusPresence).where(StudentBusPresence.school_id == user.school_id,
                                                            StudentBusPresence.trip_date == day)).all()
    detected = db.scalar(select(func.count(func.distinct(SensorEvent.student_id))).where(
        SensorEvent.school_id == user.school_id, SensorEvent.event_type == "RFID_DETECTED",
        SensorEvent.student_id.is_not(None), SensorEvent.sensor_timestamp >= start, SensorEvent.sensor_timestamp < end))
    unknown = db.scalar(select(func.count()).select_from(SensorEvent).where(
        SensorEvent.school_id == user.school_id, SensorEvent.event_type == "UNKNOWN_STUDENT",
        SensorEvent.sensor_timestamp >= start, SensorEvent.sensor_timestamp < end))
    rules = get_rules(db, user.school_id)
    now = datetime.now(UTC)
    devices = db.scalars(select(BusDevice).where(BusDevice.school_id == user.school_id, BusDevice.deleted_at.is_(None),
                                                 BusDevice.is_simulator.is_(False))).all()
    offline = sum(1 for d in devices if d.last_seen_at is None
                  or now - ts.as_utc(d.last_seen_at) > timedelta(minutes=rules.device_offline_minutes))
    open_exceptions = db.scalar(select(func.count()).select_from(TransportException).where(
        TransportException.school_id == user.school_id, TransportException.status == "OPEN"))
    state = lambda s: sum(1 for p in presences if p.state == s)  # noqa: E731
    db.commit()
    return ok(request, {
        "date": day.isoformat(),
        "students_detected": detected or 0,
        "confirmed_boardings": sum(1 for p in presences if p.boarding_confirmed_at is not None),
        "pending_boarding": state(PresenceState.BOARDING_PENDING.value)
        + state(PresenceState.SENSOR_VERIFICATION_REQUIRED.value),
        "unexpected_bus": sum(1 for p in presences if p.is_unexpected_bus and p.state != PresenceState.BOARDING_CANCELLED.value),
        "cancelled_entries": sum(1 for p in presences if p.cancelled_count > 0),
        "travelling": state(PresenceState.BOARDED.value),
        "confirmed_drops": state(PresenceState.DROP_CONFIRMED.value),
        "pending_drop": state(PresenceState.AWAITING_DROP_VERIFICATION.value),
        "unidentified_rfid": unknown or 0,
        "offline_devices": offline,
        "registered_devices": len(devices),
        "open_exceptions": open_exceptions or 0,
        "simulated_activity": any(p.is_simulated for p in presences),
    })


EVENT_LABELS = {
    "RFID_DETECTED": "RFID detected", "IR_ENTRY_DETECTED": "IR entry detected", "IR_EXIT_DETECTED": "IR exit detected",
    "UNKNOWN_STUDENT": "Unknown student", "BOARDING_PENDING": "Boarding pending", "BOARDING_CONFIRMED": "Boarding confirmed",
    "BOARDING_CANCELLED": "Boarding cancelled", "UNEXPECTED_BUS": "Unexpected bus", "DROP_PENDING": "Drop pending",
    "DROP_CONFIRMED": "Drop confirmed", "SENSOR_ERROR": "Sensor error", "GPS": "GPS fix", "IGNITION_ON": "Ignition on",
    "IGNITION_OFF": "Ignition off", "HEARTBEAT": "Heartbeat", "TRIP_STARTED": "Trip started (departure verified)",
    "TRIP_COMPLETED": "Trip completed", "ENTRY_IGNORED": "Entry ignored", "EXIT_IGNORED": "Exit ignored",
    "MANUAL_CORRECTION": "Manual correction",
}
STUDENT_EVENT_TYPES = ("RFID_DETECTED", "IR_ENTRY_DETECTED", "IR_EXIT_DETECTED", "UNKNOWN_STUDENT", "BOARDING_PENDING",
                       "BOARDING_CONFIRMED", "BOARDING_CANCELLED", "UNEXPECTED_BUS", "DROP_PENDING", "DROP_CONFIRMED",
                       "SENSOR_ERROR", "TRIP_STARTED", "TRIP_COMPLETED", "ENTRY_IGNORED", "EXIT_IGNORED",
                       "MANUAL_CORRECTION")


@router.get("/monitoring/events", response_model=SuccessResponse[dict], responses=ERROR_RESPONSES,
            summary="Live transportation event table (raw sensor + verification events)")
def monitoring_events(
    request: Request, db: DbSession, user: AdminUser, day: date | None = None,
    q: Annotated[str | None, Query(max_length=100)] = None,
    event_type: Annotated[str | None, Query(max_length=32)] = None,
    bus_code: Annotated[str | None, Query(max_length=16)] = None,
    student_id: UUID | None = None,
    scope: Literal["student", "all"] = "student",
    source: Literal["SYSTEM", "DEVICE", "SIMULATOR", "MANUAL_TAP", "MANUAL_API"] | None = None,
    sort: Literal["time", "student", "bus", "event"] = "time",
    order: Literal["asc", "desc"] = "desc",
    page: Annotated[int, Query(ge=1)] = 1,
    size: Annotated[int, Query(ge=1, le=200)] = 50,
) -> dict:
    school, day = _day(db, user.school_id, day)
    start, end = _day_bounds(school, day)
    students, buses, assigned = _names(db, user.school_id)
    query = select(SensorEvent).where(SensorEvent.school_id == user.school_id, SensorEvent.sensor_timestamp >= start,
                                      SensorEvent.sensor_timestamp < end)
    if scope == "student":
        query = query.where(SensorEvent.event_type.in_(STUDENT_EVENT_TYPES))
    if event_type:
        query = query.where(SensorEvent.event_type == event_type)
    if student_id:
        query = query.where(SensorEvent.student_id == student_id)
    if source:
        query = query.where(SensorEvent.source == source)
    if bus_code:
        query = query.where(SensorEvent.bus_id.in_([b.id for b in buses.values() if b.bus_code == bus_code] or [uuid.uuid4()]))
    rows = []
    for event in db.scalars(query.order_by(SensorEvent.sensor_timestamp.desc()).limit(5000)).all():
        student = students.get(event.student_id) if event.student_id else None
        route = assigned.get(event.student_id) if event.student_id else None
        assigned_bus = buses.get(route.bus_id) if route and route.bus_id else None
        actual = buses.get(event.bus_id) if event.bus_id else None
        rows.append({
            "id": str(event.id), "time": ts.iso_utc(event.sensor_timestamp), "received_at": ts.iso_utc(event.received_at),
            "student_id": str(student.id) if student else None, "student_name": _student_name(student),
            "student_code": student.student_code if student else None, "rfid_tag": event.rfid_tag,
            "assigned_bus": assigned_bus.bus_code if assigned_bus else None, "actual_bus": actual.bus_code if actual else None,
            "unexpected_bus": bool(assigned_bus and actual and assigned_bus.id != actual.id),
            "event_type": event.event_type, "event_label": EVENT_LABELS.get(event.event_type, event.event_type),
            "direction": event.direction, "status": event.processing_status, "source": event.source,
            "is_simulated": event.is_simulated, "is_late_sync": event.is_late_sync,
            "latitude": event.latitude, "longitude": event.longitude, "speed_kmh": event.speed_kmh,
            "ignition_on": event.ignition_on, "is_moving": event.is_moving, "details": event.details,
        })
    if q and q.strip():
        needle = q.strip().lower()
        rows = [r for r in rows if needle in " ".join(str(r[k] or "") for k in (
            "student_name", "student_code", "rfid_tag", "assigned_bus", "actual_bus", "event_label", "status")).lower()]
    key = {"time": lambda r: r["time"], "student": lambda r: (r["student_name"] or "~", r["time"]),
           "bus": lambda r: (r["actual_bus"] or "~", r["time"]), "event": lambda r: (r["event_label"], r["time"])}[sort]
    rows.sort(key=key, reverse=order == "desc")
    total = len(rows)
    offset = (page - 1) * size
    return ok(request, {"items": rows[offset:offset + size], "total": total, "page": page, "size": size,
                        "has_next": offset + size < total, "date": day.isoformat(),
                        "timezone": school.timezone if school else "UTC",
                        "event_types": sorted(EVENT_LABELS), "bus_codes": sorted(b.bus_code for b in buses.values())})


PRESENCE_FILTERS = {
    "detected": lambda p: True,
    "confirmed": lambda p: p.boarding_confirmed_at is not None,
    "pending": lambda p: p.state in {PresenceState.BOARDING_PENDING.value, PresenceState.SENSOR_VERIFICATION_REQUIRED.value},
    "unexpected": lambda p: p.is_unexpected_bus and p.state != PresenceState.BOARDING_CANCELLED.value,
    "cancelled": lambda p: p.cancelled_count > 0,
    "travelling": lambda p: p.state == PresenceState.BOARDED.value,
    "dropped": lambda p: p.state == PresenceState.DROP_CONFIRMED.value,
    "pending_drop": lambda p: p.state == PresenceState.AWAITING_DROP_VERIFICATION.value,
}


def _presence_payload(p: StudentBusPresence, session: BusTripSession | None, students: dict, buses: dict,
                      trip: StudentTrip | None = None) -> dict:
    student = students.get(p.student_id)
    status_code = presence_status(p, session)
    return {
        "id": str(p.id), "student_id": str(p.student_id), "student_name": _student_name(student),
        "student_code": student.student_code if student else None,
        "class_section": f"{student.class_name}-{student.section}" if student else None,
        "trip_date": p.trip_date.isoformat(), "direction": p.direction,
        "assigned_bus": buses[p.assigned_bus_id].bus_code if p.assigned_bus_id in buses else None,
        "actual_bus": buses[p.bus_id].bus_code if p.bus_id in buses else None,
        "is_unexpected_bus": p.is_unexpected_bus, "state": p.state, "status": status_code,
        "status_label": PRESENCE_STATUS_LABELS.get(status_code, status_code),
        "entry_count": p.entry_count, "exit_count": p.exit_count, "cancelled_count": p.cancelled_count,
        "first_entry_at": ts.iso_utc(p.first_entry_at), "last_entry_at": ts.iso_utc(p.last_entry_at),
        "entry_point": ts._point(p.entry_latitude, p.entry_longitude),
        "boarding_confirmed_at": ts.iso_utc(p.boarding_confirmed_at), "last_exit_at": ts.iso_utc(p.last_exit_at),
        "exit_point": ts._point(p.exit_latitude, p.exit_longitude), "drop_confirmed_at": ts.iso_utc(p.drop_confirmed_at),
        "bus_state": session.state if session else None, "bus_moving": session.is_moving if session else None,
        "boarding_verification": trip.boarding_verification if trip else (
            "CANCELLED" if p.state == PresenceState.BOARDING_CANCELLED.value else "PENDING"),
        "drop_verification": trip.drop_verification if trip else None,
        "trip_id": str(p.trip_id) if p.trip_id else None, "is_simulated": p.is_simulated, "note": p.note,
    }


@router.get("/monitoring/presences", response_model=SuccessResponse[dict], responses=ERROR_RESPONSES,
            summary="Per-student sensor activity for a day (filter matches the dashboard cards)")
def monitoring_presences(
    request: Request, db: DbSession, user: AdminUser, day: date | None = None,
    filter: Literal[tuple(PRESENCE_FILTERS)] = "detected",  # noqa: A002
    q: Annotated[str | None, Query(max_length=100)] = None,
    bus_code: Annotated[str | None, Query(max_length=16)] = None,
    page: Annotated[int, Query(ge=1)] = 1,
    size: Annotated[int, Query(ge=1, le=200)] = 50,
) -> dict:
    school, day = _day(db, user.school_id, day)
    students, buses, _ = _names(db, user.school_id)
    presences = [p for p in db.scalars(select(StudentBusPresence).where(
        StudentBusPresence.school_id == user.school_id, StudentBusPresence.trip_date == day)
        .order_by(StudentBusPresence.updated_at.desc())).all() if PRESENCE_FILTERS[filter](p)]
    sessions = {s.id: s for s in db.scalars(select(BusTripSession).where(BusTripSession.school_id == user.school_id,
                                                                         BusTripSession.trip_date == day))}
    trips = {t.id: t for t in db.scalars(select(StudentTrip).where(StudentTrip.school_id == user.school_id,
                                                                   StudentTrip.trip_date == day))}
    rows = [_presence_payload(p, sessions.get(p.session_id), students, buses, trips.get(p.trip_id)) for p in presences]
    if bus_code:
        rows = [r for r in rows if bus_code in (r["actual_bus"], r["assigned_bus"])]
    if q and q.strip():
        needle = q.strip().lower()
        rows = [r for r in rows if needle in f"{r['student_name']} {r['student_code']} {r['actual_bus']}".lower()]
    total = len(rows)
    offset = (page - 1) * size
    return ok(request, {"items": rows[offset:offset + size], "total": total, "page": page, "size": size,
                        "has_next": offset + size < total, "date": day.isoformat(), "filter": filter})


@router.get("/monitoring/sessions", response_model=SuccessResponse[dict], responses=ERROR_RESPONSES,
            summary="Bus trip lifecycle (parked → departure verification → travelling → completed) for a day")
def monitoring_sessions(request: Request, db: DbSession, user: AdminUser, day: date | None = None) -> dict:
    _, day = _day(db, user.school_id, day)
    _, buses, _ = _names(db, user.school_id)
    rows = []
    for s in db.scalars(select(BusTripSession).where(BusTripSession.school_id == user.school_id,
                                                     BusTripSession.trip_date == day)
                        .order_by(BusTripSession.direction, BusTripSession.created_at)).all():
        counts = dict(db.execute(select(StudentBusPresence.state, func.count()).where(
            StudentBusPresence.session_id == s.id).group_by(StudentBusPresence.state)).all())
        rows.append({
            "id": str(s.id), "bus_code": buses[s.bus_id].bus_code if s.bus_id in buses else None,
            "direction": s.direction, "state": s.state, "ignition_on": s.ignition_on, "is_moving": s.is_moving,
            "speed_kmh": s.last_speed_kmh, "location": ts._point(s.last_latitude, s.last_longitude),
            "departure_verified_at": ts.iso_utc(s.departure_verified_at), "completed_at": ts.iso_utc(s.completed_at),
            "last_event_at": ts.iso_utc(s.last_event_at), "is_simulated": s.is_simulated, "students": counts,
        })
    return ok(request, {"items": rows, "date": day.isoformat()})


@router.get("/monitoring/exceptions", response_model=SuccessResponse[dict], responses=ERROR_RESPONSES,
            summary="Transport exceptions for review")
def monitoring_exceptions(
    request: Request, db: DbSession, user: AdminUser,
    status_filter: Annotated[Literal["OPEN", "RESOLVED", "DISMISSED", "ALL"], Query(alias="status")] = "OPEN",
    exception_type: Annotated[str | None, Query(max_length=40)] = None,
    date_from: date | None = None, date_to: date | None = None,
    q: Annotated[str | None, Query(max_length=100)] = None,
    page: Annotated[int, Query(ge=1)] = 1,
    size: Annotated[int, Query(ge=1, le=200)] = 50,
) -> dict:
    _sweep(db, user.school_id)
    school = db.get(School, user.school_id)
    students, buses, assigned = _names(db, user.school_id)
    query = select(TransportException).where(TransportException.school_id == user.school_id)
    if status_filter != "ALL":
        query = query.where(TransportException.status == status_filter)
    if exception_type:
        query = query.where(TransportException.exception_type == exception_type)
    if date_from:
        query = query.where(TransportException.occurred_at >= _day_bounds(school, date_from)[0])
    if date_to:
        query = query.where(TransportException.occurred_at < _day_bounds(school, date_to)[1])
    rows = []
    for e in db.scalars(query.order_by(TransportException.occurred_at.desc()).limit(5000)).all():
        student = students.get(e.student_id) if e.student_id else None
        route = assigned.get(e.student_id) if e.student_id else None
        rows.append({
            "id": str(e.id), "type": e.exception_type, "title": e.title, "severity": e.severity, "status": e.status,
            "message": e.message, "occurred_at": ts.iso_utc(e.occurred_at), "occurrences": e.occurrences,
            "student_id": str(student.id) if student else None, "student_name": _student_name(student),
            "bus_code": buses[e.bus_id].bus_code if e.bus_id in buses else None,
            "assigned_bus": buses[route.bus_id].bus_code if route and route.bus_id in buses else None,
            "presence_id": str(e.presence_id) if e.presence_id else None, "is_simulated": e.is_simulated,
            "details": e.details, "resolution": e.resolution, "resolution_reason": e.resolution_reason,
            "resolved_at": ts.iso_utc(e.resolved_at),
        })
    if q and q.strip():
        needle = q.strip().lower()
        rows = [r for r in rows if needle in f"{r['title']} {r['message']} {r['student_name']} {r['bus_code']}".lower()]
    counts = dict(db.execute(select(TransportException.exception_type, func.count()).where(
        TransportException.school_id == user.school_id, TransportException.status == "OPEN")
        .group_by(TransportException.exception_type)).all())
    total = len(rows)
    offset = (page - 1) * size
    return ok(request, {"items": rows[offset:offset + size], "total": total, "page": page, "size": size,
                        "has_next": offset + size < total, "open_by_type": counts, "types": EXCEPTION_TITLES,
                        "timezone": school.timezone if school else "UTC"})


class ResolveRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    resolution: Literal["RESOLVED", "DISMISSED"]
    reason: str = Field(min_length=5, max_length=500)


@router.post("/monitoring/exceptions/{exception_id}/resolve", response_model=SuccessResponse[dict],
             responses=ERROR_RESPONSES, summary="Resolve or dismiss an exception (reason required, audit logged)")
def resolve_exception(request: Request, exception_id: UUID, body: ResolveRequest, db: DbSession, user: AdminUser) -> dict:
    exception = db.get(TransportException, exception_id)
    if exception is None or exception.school_id != user.school_id:
        raise ApiError(404, "EXCEPTION_NOT_FOUND", "Exception not found")
    if exception.status != "OPEN":
        raise ApiError(409, "EXCEPTION_CLOSED", "This exception is already closed")
    exception.status = body.resolution
    exception.resolution = "MANUAL"
    exception.resolution_reason = body.reason
    exception.resolved_at = datetime.now(UTC)
    exception.resolved_by_user_id = user.id
    audit_service.record(db, action="transport.exception.resolve", outcome="SUCCESS", request=request,
                         school_id=user.school_id, actor_user_id=user.id, entity_type="transport_exception",
                         entity_id=str(exception.id),
                         details={"type": exception.exception_type, "resolution": body.resolution, "reason": body.reason})
    db.commit()
    return ok(request, {"id": str(exception.id), "status": exception.status}, "Exception updated")


class CorrectionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    action: Literal["CONFIRM_BOARDING", "CANCEL_BOARDING", "CONFIRM_DROP"]
    reason: str = Field(min_length=5, max_length=500)


@router.post("/monitoring/presences/{presence_id}/correct", response_model=SuccessResponse[dict],
             responses=ERROR_RESPONSES, summary="Manually correct a student's sensor status (reason required, audit logged)")
def correct_presence(request: Request, presence_id: UUID, body: CorrectionRequest, db: DbSession, user: AdminUser) -> dict:
    presence = db.get(StudentBusPresence, presence_id)
    if presence is None or presence.school_id != user.school_id:
        raise ApiError(404, "PRESENCE_NOT_FOUND", "Sensor activity record not found")
    session = db.get(BusTripSession, presence.session_id)
    processor = SensorProcessor(db, user.school_id)
    before = presence.state
    now = datetime.now(UTC)
    allowed = {
        "CONFIRM_BOARDING": {PresenceState.BOARDING_PENDING.value, PresenceState.SENSOR_VERIFICATION_REQUIRED.value},
        "CANCEL_BOARDING": {PresenceState.BOARDING_PENDING.value, PresenceState.SENSOR_VERIFICATION_REQUIRED.value,
                            PresenceState.BOARDED.value},
        "CONFIRM_DROP": {PresenceState.AWAITING_DROP_VERIFICATION.value, PresenceState.BOARDED.value},
    }[body.action]
    if before not in allowed:
        raise ApiError(409, "CORRECTION_NOT_ALLOWED", f"Cannot {body.action.lower().replace('_', ' ')} from state {before}")
    if body.action == "CONFIRM_BOARDING":
        presence.last_entry_at = presence.last_entry_at or now
        processor._confirm_boarding(presence, session, now)
        trip = db.get(StudentTrip, presence.trip_id)
        trip.boarding_verification = "MANUAL"
    elif body.action == "CANCEL_BOARDING":
        presence.state = PresenceState.BOARDING_CANCELLED.value
        presence.cancelled_count += 1
        trip = db.get(StudentTrip, presence.trip_id) if presence.trip_id else None
        if trip is not None:
            trip.status = TripStatus.MISSED.value
            trip.boarded_at = None
            trip.boarding_verification = "MANUAL_CANCELLED"
        processor._sync_journey(presence)
    else:
        presence.state = PresenceState.DROP_CONFIRMED.value
        presence.drop_confirmed_at = now
        presence.last_exit_at = presence.last_exit_at or now
        trip = db.get(StudentTrip, presence.trip_id) if presence.trip_id else None
        if trip is not None:
            trip.dropped_at = trip.dropped_at or presence.last_exit_at
            trip.status = TripStatus.COMPLETED.value
            trip.drop_verification = "MANUAL"
        processor._sync_journey(presence)
    presence.note = f"Manual correction: {body.reason}"
    processor._derived("MANUAL_CORRECTION", now, presence=presence, session=session,
                       details={"action": body.action, "reason": body.reason, "by": user.email, "previous_state": before})
    audit_service.record(db, action="transport.presence.correct", outcome="SUCCESS", request=request,
                         school_id=user.school_id, actor_user_id=user.id, entity_type="student_bus_presence",
                         entity_id=str(presence.id), details={"action": body.action, "reason": body.reason,
                                                              "previous_state": before, "new_state": presence.state})
    db.commit()
    return ok(request, {"id": str(presence.id), "previous_state": before, "state": presence.state}, "Correction saved")


# --------------------------------------------------------------------------- journeys report
JOURNEY_VIEWS = ("all", "unexpected", "cancelled", "incomplete")
JOURNEY_COLUMNS = ["student_code", "student_name", "trip_date", "trip_type", "assigned_bus", "actual_bus",
                   "assigned_route", "actual_route", "boarding_location", "boarding_time", "drop_location", "drop_time",
                   "boarding_verification", "drop_verification", "trip_status"]


@router.get("/monitoring/journeys", response_model=SuccessResponse[dict], responses=ERROR_RESPONSES,
            summary="Verified student travel history across students (daily / monthly), with CSV export")
def monitoring_journeys(
    request: Request, db: DbSession, user: AdminUser,
    date_from: date | None = None, date_to: date | None = None,
    month: Annotated[str | None, Query(pattern=r"^\d{4}-(0[1-9]|1[0-2])$")] = None,
    q: Annotated[str | None, Query(max_length=100)] = None,
    bus_code: Annotated[str | None, Query(max_length=16)] = None,
    route_code: Annotated[str | None, Query(max_length=16)] = None,
    view: Literal[JOURNEY_VIEWS] = "all",
    verified_only: bool = False,
    format: Literal["json", "csv"] = "json",  # noqa: A002
    page: Annotated[int, Query(ge=1)] = 1,
    size: Annotated[int, Query(ge=1, le=200)] = 50,
):
    school = db.get(School, user.school_id)
    today = ts.school_today(school)
    if month:
        year, mon = (int(part) for part in month.split("-"))
        date_from = date(year, mon, 1)
        date_to = (date(year + (mon == 12), mon % 12 + 1, 1)) - timedelta(days=1)
    date_from = date_from or (date_to or today)
    date_to = date_to or date_from
    if date_from > date_to:
        raise ApiError(422, "INVALID_DATE_RANGE", "'From' date must be on or before the 'To' date")
    if (date_to - date_from).days > 92:
        raise ApiError(422, "RANGE_TOO_LARGE", "Choose a range of at most 92 days")
    students, buses, _ = _names(db, user.school_id)
    routes = {r.id: r for r in db.scalars(select(TransportRoute).where(TransportRoute.school_id == user.school_id))}
    rows = []
    if view == "cancelled":
        for p in db.scalars(select(StudentBusPresence).where(
                StudentBusPresence.school_id == user.school_id, StudentBusPresence.cancelled_count > 0,
                StudentBusPresence.trip_date >= date_from, StudentBusPresence.trip_date <= date_to)).all():
            student = students.get(p.student_id)
            rows.append({
                "id": str(p.id), "student_id": str(p.student_id), "student_code": student.student_code if student else None,
                "student_name": _student_name(student), "trip_date": p.trip_date.isoformat(), "trip_type": p.direction,
                "assigned_bus": buses[p.assigned_bus_id].bus_code if p.assigned_bus_id in buses else None,
                "actual_bus": buses[p.bus_id].bus_code if p.bus_id in buses else None,
                "assigned_route": None, "actual_route": None,
                "boarding_location": _point_text(p.entry_latitude, p.entry_longitude),
                "boarding_time": ts.iso_utc(p.last_entry_at), "drop_location": _point_text(p.exit_latitude, p.exit_longitude),
                "drop_time": ts.iso_utc(p.last_exit_at), "boarding_verification": "CANCELLED", "drop_verification": None,
                "trip_status": f"Cancelled parked-bus entry ({p.cancelled_count}x)", "is_unexpected_bus": p.is_unexpected_bus,
                "is_simulated": p.is_simulated, "source": "SENSOR",
            })
    else:
        query = select(StudentTrip).where(StudentTrip.school_id == user.school_id, StudentTrip.trip_date >= date_from,
                                          StudentTrip.trip_date <= date_to)
        if verified_only:
            query = query.where(StudentTrip.boarding_verification.in_(("CONFIRMED", "MANUAL")))
        for trip in db.scalars(query).all():
            student = students.get(trip.student_id)
            flags = ts.trip_flags(trip, today)
            incomplete = flags["missed_boarding"] or flags["missing_drop_confirmation"] or (
                trip.boarded_at is not None and trip.dropped_at is None)
            if view == "unexpected" and not trip.is_unexpected_bus:
                continue
            if view == "incomplete" and not incomplete:
                continue
            rows.append({
                "id": str(trip.id), "student_id": str(trip.student_id),
                "student_code": student.student_code if student else None, "student_name": _student_name(student),
                "trip_date": trip.trip_date.isoformat(), "trip_type": trip.direction,
                "assigned_bus": buses[trip.assigned_bus_id].bus_code if trip.assigned_bus_id in buses else None,
                "actual_bus": buses[trip.bus_id].bus_code if trip.bus_id in buses else None,
                "assigned_route": routes[trip.assigned_route_id].route_code if trip.assigned_route_id in routes else None,
                "actual_route": routes[trip.route_id].route_code if trip.route_id in routes else None,
                "boarding_location": trip.pickup_location or _point_text(trip.boarding_latitude, trip.boarding_longitude),
                "boarding_time": ts.iso_utc(trip.boarded_at),
                "drop_location": trip.drop_location or _point_text(trip.drop_latitude, trip.drop_longitude),
                "drop_time": ts.iso_utc(trip.dropped_at),
                "boarding_verification": trip.boarding_verification or "NOT_VERIFIED",
                "drop_verification": trip.drop_verification or ("NOT_VERIFIED" if trip.dropped_at else None),
                "trip_status": trip.status, "is_unexpected_bus": trip.is_unexpected_bus,
                "is_simulated": trip.source == "SIMULATOR", "source": trip.source,
            })
    if bus_code:
        rows = [r for r in rows if bus_code in (r["actual_bus"], r["assigned_bus"])]
    if route_code:
        rows = [r for r in rows if route_code in (r["actual_route"], r["assigned_route"])]
    if q and q.strip():
        needle = q.strip().lower()
        rows = [r for r in rows if needle in f"{r['student_name']} {r['student_code']}".lower()]
    rows.sort(key=lambda r: (r["trip_date"], r["trip_type"] == "EVENING", r["student_name"] or ""), reverse=True)

    if format == "csv":
        buffer = io.StringIO()
        writer = csv.writer(buffer)
        writer.writerow([column.replace("_", " ").title() for column in JOURNEY_COLUMNS])
        for row in rows:
            writer.writerow([_csv_safe(row[column]) for column in JOURNEY_COLUMNS])
        filename = f"student-journeys-{date_from}-to-{date_to}{'-' + view if view != 'all' else ''}.csv"
        return Response(content=buffer.getvalue(), media_type="text/csv",
                        headers={"Content-Disposition": f'attachment; filename="{filename}"'})
    total = len(rows)
    offset = (page - 1) * size
    return ok(request, {"items": rows[offset:offset + size], "total": total, "page": page, "size": size,
                        "has_next": offset + size < total, "date_from": date_from.isoformat(),
                        "date_to": date_to.isoformat(), "timezone": school.timezone if school else "UTC"})


def _point_text(lat: float | None, lng: float | None) -> str | None:
    return None if lat is None or lng is None else f"{lat:.5f}, {lng:.5f}"


def _csv_safe(value) -> str:
    text = "" if value is None else str(value)
    # Prevent spreadsheet formula injection from free-text values.
    return "'" + text if re.match(r"^[=+\-@]", text) else text


# --------------------------------------------------------------------------- rules
class RulesUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    correlation_window_seconds: int = Field(ge=1, le=30)
    duplicate_rfid_window_seconds: int = Field(ge=5, le=300)
    departure_min_speed_kmh: float = Field(ge=3, le=40)
    departure_min_moving_seconds: int = Field(ge=10, le=600)
    departure_min_distance_m: float = Field(ge=20, le=5000)
    stationary_speed_kmh: float = Field(ge=0.5, le=10)
    geofence_latitude: float | None = Field(default=None, ge=-90, le=90)
    geofence_longitude: float | None = Field(default=None, ge=-180, le=180)
    geofence_radius_m: float = Field(ge=20, le=5000)
    drop_location_radius_m: float = Field(ge=20, le=5000)
    device_offline_minutes: int = Field(ge=1, le=120)
    max_future_skew_seconds: int = Field(ge=10, le=3600)
    max_offline_sync_hours: int = Field(ge=1, le=720)

    @model_validator(mode="after")
    def _check(self) -> "RulesUpdate":
        if self.stationary_speed_kmh >= self.departure_min_speed_kmh:
            raise ValueError("Stationary speed must be lower than the departure speed")
        if (self.geofence_latitude is None) != (self.geofence_longitude is None):
            raise ValueError("Geofence latitude and longitude must be set together")
        return self


@router.get("/monitoring/rules", response_model=SuccessResponse[dict], responses=ERROR_RESPONSES,
            summary="Current verification thresholds")
def read_rules(request: Request, db: DbSession, user: AdminUser) -> dict:
    payload = rules_payload(get_rules(db, user.school_id))
    db.commit()
    return ok(request, {"rules": payload, "defaults": DEFAULT_RULES})


@router.put("/monitoring/rules", response_model=SuccessResponse[dict], responses=ERROR_RESPONSES,
            summary="Update verification thresholds (audit logged)")
def update_rules(request: Request, body: RulesUpdate, db: DbSession, user: SchoolAdmin) -> dict:
    rules = get_rules(db, user.school_id)
    before = rules_payload(rules)
    for key, value in body.model_dump().items():
        setattr(rules, key, value)
    audit_service.record(db, action="transport.rules.update", outcome="SUCCESS", request=request,
                         school_id=user.school_id, actor_user_id=user.id, entity_type="transport_rules",
                         entity_id=str(rules.id), details={"before": before, "after": body.model_dump()})
    db.commit()
    return ok(request, {"rules": rules_payload(rules)}, "Rules updated")


# --------------------------------------------------------------------------- simulator
class SimulatorRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    bus_id: UUID | None = None
    student_id: UUID | None = None


@router.get("/monitoring/simulator", response_model=SuccessResponse[dict], responses=ERROR_RESPONSES,
            summary="Available simulator scenarios")
def simulator_info(request: Request, user: AdminUser) -> dict:
    return ok(request, {"enabled": not get_settings().is_production, "scenarios": iot_simulator.SCENARIOS})


@router.post("/monitoring/simulator/{scenario}", response_model=SuccessResponse[dict], responses=ERROR_RESPONSES,
             summary="Run a simulated RFID/IR/GPS scenario through the real processing pipeline (non-production only)")
def run_simulator(request: Request, scenario: str, body: SimulatorRequest, db: DbSession, user: AdminUser) -> dict:
    if get_settings().is_production:
        raise ApiError(403, "SIMULATOR_DISABLED", "The sensor simulator is disabled in production")
    started = datetime.now(UTC)
    try:
        result = iot_simulator.run_scenario(db, user.school_id, scenario, bus_id=body.bus_id, student_id=body.student_id)
    except ValueError as exc:
        raise ApiError(422, "SIMULATOR_INVALID", str(exc)) from exc
    audit_service.record(db, action="transport.simulator.run", outcome="SUCCESS", request=request,
                         school_id=user.school_id, actor_user_id=user.id, entity_type="simulator", entity_id=scenario,
                         details={"bus": result["bus_code"], "students": [s["name"] for s in result["students"]]})
    students, buses, _ = _names(db, user.school_id)
    school = db.get(School, user.school_id)
    today = ts.school_today(school)
    outcome = []
    for item in result["students"]:
        # Only report presence records touched by this run, not earlier activity of the same student.
        presence = next((p for p in db.scalars(select(StudentBusPresence).where(
            StudentBusPresence.student_id == uuid.UUID(item["id"]), StudentBusPresence.trip_date == today)
            .order_by(StudentBusPresence.updated_at.desc())).all() if ts.as_utc(p.updated_at) >= started), None)
        session = db.get(BusTripSession, presence.session_id) if presence else None
        outcome.append(_presence_payload(presence, session, students, buses) if presence else
                       {"student_id": item["id"], "student_name": item["name"], "status": "NOT_YET_BOARDED",
                        "status_label": "No boarding recorded (see Exceptions)"})
    db.commit()
    return ok(request, {**result, "outcome": outcome}, f"Simulated scenario '{scenario}' processed")
