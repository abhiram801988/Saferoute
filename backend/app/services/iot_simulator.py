"""Test-mode simulator: generates RFID / IR / GPS / ignition events for the real-world scenarios and feeds them
through the same SensorProcessor used by physical devices. Every event is flagged ``is_simulated`` and comes from a
dedicated simulator device (``SIM-<bus>``), so simulated activity is always distinguishable from real devices.
"""

import hashlib
import math
import secrets
import uuid
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import (
    Bus,
    BusDevice,
    RfidTag,
    Student,
    StudentTransportAssignment,
    TransportRoute,
    TripDirection,
)
from app.services import transport_service as ts
from app.services.sensor_processor import IncomingEvent, SensorProcessor

SCENARIOS = {
    "parked_enter_exit": "Student enters a parked bus and gets out again (must NOT board)",
    "board_and_depart": "Student enters a parked bus and stays inside until a verified departure",
    "multiple_entries": "Student enters and exits several times, then stays for departure",
    "unexpected_bus": "Student boards a bus other than their assigned bus and travels",
    "two_students": "Two students board together through the door at the same moment",
    "duplicate_rfid": "Tag is read repeatedly at the door without extra crossings",
    "rfid_without_ir": "Tag read at the door but no IR crossing detected",
    "ir_without_rfid": "Person crosses the IR beam without a readable tag",
    "ignition_no_movement": "Engine started, bus stays stationary (must NOT confirm boarding)",
    "full_trip": "Board, verified departure, drop at the expected location, trip completed",
    "drop_unexpected_location": "Board and travel, student gets down far from the expected drop point",
    "drop_while_moving": "Exit detected while the bus is still moving",
    "offline_sync": "Device offline during boarding and departure; buffered events synced later",
    "unknown_tag": "Unregistered RFID tag read at the door",
}

DEFAULT_ORIGIN = (12.9716, 77.5946)


@dataclass
class Timeline:
    start: datetime
    position: tuple[float, float]
    events: list[IncomingEvent] = field(default_factory=list)
    clock: datetime | None = None

    def __post_init__(self) -> None:
        self.clock = self.start

    def _uid(self) -> str:
        return f"sim-{uuid.uuid4().hex}"

    def wait(self, seconds: float) -> None:
        self.clock += timedelta(seconds=seconds)

    def gps(self, speed: float, ignition: bool | None = True) -> None:
        self.events.append(IncomingEvent(self._uid(), "GPS", self.clock, latitude=self.position[0],
                                         longitude=self.position[1], speed_kmh=speed, ignition_on=ignition))

    def ignition(self, on: bool) -> None:
        self.events.append(IncomingEvent(self._uid(), "IGNITION", self.clock, ignition_on=on, latitude=self.position[0],
                                         longitude=self.position[1], speed_kmh=0))

    def rfid(self, tag: str) -> None:
        self.events.append(IncomingEvent(self._uid(), "RFID", self.clock, tag_id=tag))

    def ir(self, direction: str) -> None:
        self.events.append(IncomingEvent(self._uid(), "IR", self.clock, direction=direction))

    def cross(self, tag: str, direction: str, rfid_first: bool = True) -> None:
        if rfid_first:
            self.rfid(tag)
            self.wait(1)
            self.ir(direction)
        else:
            self.ir(direction)
            self.wait(1)
            self.rfid(tag)
        self.wait(2)

    def stationary(self, seconds: int, ignition: bool | None = True) -> None:
        for _ in range(max(1, seconds // 15)):
            self.gps(0, ignition)
            self.wait(15)

    def drive_to(self, target: tuple[float, float], speed_kmh: float = 30) -> None:
        """Move in 15-second GPS steps at ``speed_kmh`` until ``target`` is reached."""
        lat, lng = self.position
        distance_m = ts.haversine_km(lat, lng, target[0], target[1]) * 1000
        steps = max(4, math.ceil(distance_m / (speed_kmh / 3.6 * 15)))
        for step in range(1, steps + 1):
            fraction = step / steps
            self.position = (lat + (target[0] - lat) * fraction, lng + (target[1] - lng) * fraction)
            self.wait(15)
            self.gps(speed_kmh)

    def stop(self) -> None:
        self.wait(10)
        self.gps(0)
        self.wait(10)
        self.gps(0)


def _offset(point: tuple[float, float], north_m: float, east_m: float) -> tuple[float, float]:
    return (point[0] + north_m / 111_320, point[1] + east_m / (111_320 * math.cos(math.radians(point[0]))))


def simulator_device(db: Session, bus: Bus) -> BusDevice:
    code = f"SIM-{bus.bus_code}-{str(bus.id)[:8]}"
    device = db.scalars(select(BusDevice).where(BusDevice.device_code == code)).first()
    if device is None:
        device = BusDevice(school_id=bus.school_id, bus_id=bus.id, device_code=code, is_simulator=True,
                           api_key_hash=hashlib.sha256(secrets.token_bytes(32)).hexdigest(), firmware_version="simulator")
        db.add(device)
        db.flush()
    return device


def simulator_tag(db: Session, student: Student) -> str:
    tag = db.scalars(select(RfidTag).where(RfidTag.student_id == student.id, RfidTag.deleted_at.is_(None))).first()
    if tag is None:
        tag = RfidTag(school_id=student.school_id, student_id=student.id, tag_code=f"SIM-{student.student_code}")
        db.add(tag)
        db.flush()
    return tag.tag_code


def _assigned_bus(db: Session, student: Student) -> Bus | None:
    assignment = db.scalars(select(StudentTransportAssignment)
                            .where(StudentTransportAssignment.student_id == student.id)).first()
    route = db.get(TransportRoute, assignment.route_id) if assignment else None
    return db.get(Bus, route.bus_id) if route and route.bus_id else None


def _riders(db: Session, bus: Bus, count: int) -> list[Student]:
    rows = db.execute(
        select(Student).join(StudentTransportAssignment, StudentTransportAssignment.student_id == Student.id)
        .join(TransportRoute, TransportRoute.id == StudentTransportAssignment.route_id)
        .where(TransportRoute.bus_id == bus.id, Student.deleted_at.is_(None))
        .order_by(Student.student_code).limit(count)
    ).scalars().all()
    if len(rows) < count:
        extra = db.scalars(select(Student).where(Student.school_id == bus.school_id, Student.deleted_at.is_(None),
                                                 Student.id.not_in([s.id for s in rows] or [uuid.uuid4()]))
                           .order_by(Student.student_code).limit(count - len(rows))).all()
        rows = [*rows, *extra]
    return list(rows)


def run_scenario(db: Session, school_id: uuid.UUID, scenario: str, *, bus_id: uuid.UUID | None = None,
                 student_id: uuid.UUID | None = None, now: datetime | None = None) -> dict:
    if scenario not in SCENARIOS:
        raise ValueError(f"Unknown scenario '{scenario}'")
    now = ts.as_utc(now) or datetime.now(UTC)
    buses = db.scalars(select(Bus).where(Bus.school_id == school_id, Bus.deleted_at.is_(None)).order_by(Bus.bus_code)).all()
    if not buses:
        raise ValueError("The school has no buses to simulate")
    student = db.get(Student, student_id) if student_id else None
    if student is not None and student.school_id != school_id:
        raise ValueError("Student not found")
    bus = db.get(Bus, bus_id) if bus_id else None
    if bus is not None and bus.school_id != school_id:
        raise ValueError("Bus not found")
    if scenario == "unexpected_bus":
        student = student or _riders(db, buses[0], 1)[0]
        assigned = _assigned_bus(db, student)
        if bus is None or (assigned and bus.id == assigned.id):
            bus = next((candidate for candidate in buses if not assigned or candidate.id != assigned.id), buses[0])
    else:
        bus = bus or (_assigned_bus(db, student) if student else None) or buses[0]
    students = [student] if student else []
    needed = 2 if scenario == "two_students" else 1
    if len(students) < needed:
        students += [s for s in _riders(db, bus, needed + 1) if s not in students][:needed - len(students)]
    tags = [simulator_tag(db, s) for s in students]

    processor = SensorProcessor(db, school_id, now=now)
    rules = processor.rules
    school_point = (rules.geofence_latitude, rules.geofence_longitude) if rules.geofence_latitude is not None \
        else DEFAULT_ORIGIN
    assignment = db.scalars(select(StudentTransportAssignment)
                            .where(StudentTransportAssignment.student_id == students[0].id)).first()
    morning = ts.direction_for(now.astimezone(ts.school_zone(processor.school))) == TripDirection.MORNING.value
    home = (assignment.pickup_latitude, assignment.pickup_longitude) if assignment and assignment.pickup_latitude \
        else _offset(school_point, 2500, 1800)
    start_point = home if morning else school_point
    destination = school_point if morning else ((assignment.drop_latitude, assignment.drop_longitude)
                                                if assignment and assignment.drop_latitude else home)

    line = Timeline(start=now, position=start_point)
    tag = tags[0]
    min_moving = rules.departure_min_moving_seconds

    line.ignition(False)
    line.wait(5)
    if scenario == "parked_enter_exit":
        line.cross(tag, "ENTRY")
        line.stationary(60, ignition=False)
        line.cross(tag, "EXIT")
    elif scenario == "ignition_no_movement":
        line.cross(tag, "ENTRY")
        line.ignition(True)
        line.stationary(min_moving * 4)
    elif scenario == "duplicate_rfid":
        line.cross(tag, "ENTRY")
        for _ in range(4):
            line.wait(3)
            line.rfid(tag)
        line.wait(30)
    elif scenario == "rfid_without_ir":
        line.rfid(tag)
        line.wait(30)
    elif scenario == "ir_without_rfid":
        line.ir("ENTRY")
        line.wait(30)
    elif scenario == "unknown_tag":
        line.rfid(f"UNKNOWN-{secrets.token_hex(3).upper()}")
        line.wait(1)
        line.ir("ENTRY")
        line.wait(30)
    else:
        if scenario == "multiple_entries":
            for _ in range(2):
                line.cross(tag, "ENTRY")
                line.wait(20)
                line.cross(tag, "EXIT", rfid_first=False)
                line.wait(20)
        line.cross(tag, "ENTRY")
        if scenario == "two_students":
            line.rfid(tags[1])
            line.wait(0.5)
            line.ir("ENTRY")
            line.wait(1)
        line.ignition(True)
        line.stationary(30)
        travel_target = destination
        if scenario == "drop_unexpected_location":
            travel_target = _offset(destination, -1800, -1500)
        line.drive_to(travel_target)
        if scenario == "drop_while_moving":
            line.cross(tag, "EXIT")
        elif scenario not in {"board_and_depart", "unexpected_bus", "two_students", "multiple_entries", "offline_sync"}:
            line.stop()
            line.cross(tag, "EXIT")
            if scenario == "full_trip" and not morning:
                line.drive_to(school_point)
            line.stop()
            line.ignition(False)

    device = simulator_device(db, bus)
    # Anchor the timeline so it ends just before "now"; offline_sync ends earlier so the whole batch is late.
    end_at = now - timedelta(minutes=3 if scenario == "offline_sync" else 0, seconds=5)
    shift = end_at - line.clock
    events = line.events
    for event in events:
        event.timestamp = event.timestamp + shift
    # Scenarios are replayed as one batch; only the offline scenario represents genuinely late delivery.
    results = processor.ingest(bus, events, device=device, source="SIMULATOR", is_simulated=True,
                               detect_late_sync=scenario == "offline_sync")
    db.flush()
    return {
        "scenario": scenario,
        "description": SCENARIOS[scenario],
        "bus_id": str(bus.id),
        "bus_code": bus.bus_code,
        "device_code": device.device_code,
        "students": [{"id": str(s.id), "name": f"{s.first_name} {s.last_name}".strip(), "tag": t}
                     for s, t in zip(students, tags, strict=True)],
        "events_sent": len(events),
        "event_statuses": _count(result["status"] for result in results),
        "late_synced": sum(1 for event in events if now - ts.as_utc(event.timestamp) > timedelta(minutes=2))
        if scenario == "offline_sync" else 0,
    }


def _count(values) -> dict[str, int]:
    counts: dict[str, int] = {}
    for value in values:
        counts[value] = counts.get(value, 0) + 1
    return counts
