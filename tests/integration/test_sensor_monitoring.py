"""Real-world RFID + IR scenarios: parked-bus filtering, trip verification, unexpected bus, drops, offline sync."""

from datetime import UTC, datetime, time, timedelta

import pytest
from sqlalchemy import select

from app.models import (
    AuditLog,
    Bus,
    BusDevice,
    BusTripSession,
    RfidTag,
    SensorEvent,
    Student,
    StudentBusPresence,
    StudentTransportAssignment,
    StudentTrip,
    TransportException,
    TransportRoute,
)
from app.services.iot_simulator import Timeline, _offset
from app.services.sensor_processor import SensorProcessor, get_rules

SCHOOL = (12.9716, 77.5946)
HOME = _offset(SCHOOL, 2500, 1800)
MORNING_NOW = datetime(2026, 3, 10, 3, 30, tzinfo=UTC)   # 09:00 Asia/Kolkata
EVENING_NOW = datetime(2026, 3, 10, 11, 30, tzinfo=UTC)  # 17:00 Asia/Kolkata


@pytest.fixture
def fleet(db, school_a):
    rules = get_rules(db, school_a.id)
    rules.geofence_latitude, rules.geofence_longitude = SCHOOL
    bus_a = Bus(school_id=school_a.id, bus_code="BUS-05", registration_number="KA01IR0005", seating_capacity=40)
    bus_b = Bus(school_id=school_a.id, bus_code="BUS-08", registration_number="KA01IR0008", seating_capacity=40)
    db.add_all([bus_a, bus_b])
    db.flush()
    route = TransportRoute(school_id=school_a.id, route_code="R-05", name="Route 5", bus_id=bus_a.id)
    db.add(route)
    db.flush()
    students = []
    for code, first in (("ST-ARUN", "Arun"), ("ST-BALA", "Bala")):
        student = Student(school_id=school_a.id, student_code=code, admission_number=f"ADM-{code}", first_name=first,
                          last_name="Kumar", class_name="5", section="A")
        db.add(student)
        db.flush()
        db.add_all([
            RfidTag(school_id=school_a.id, student_id=student.id, tag_code=f"TAG-{first.upper()}"),
            StudentTransportAssignment(school_id=school_a.id, student_id=student.id, route_id=route.id,
                                       pickup_location="Home stop", pickup_latitude=HOME[0], pickup_longitude=HOME[1],
                                       pickup_time=time(8, 0), drop_location="Home stop", drop_latitude=HOME[0],
                                       drop_longitude=HOME[1], drop_time=time(16, 0)),
        ])
        students.append(student)
    devices = {}
    for bus in (bus_a, bus_b):
        device = BusDevice(school_id=school_a.id, bus_id=bus.id, device_code=f"DEV-{bus.bus_code}", api_key_hash="x" * 64)
        db.add(device)
        devices[bus.id] = device
    db.commit()
    return {"school": school_a, "a": bus_a, "b": bus_b, "arun": students[0], "bala": students[1], "devices": devices}


def _run(db, fleet, bus, line, now):
    results = SensorProcessor(db, fleet["school"].id, now=now).ingest(bus, line.events, device=fleet["devices"][bus.id])
    db.commit()
    return results


def _presence(db, student):
    return db.scalars(select(StudentBusPresence).where(StudentBusPresence.student_id == student.id)
                      .order_by(StudentBusPresence.updated_at.desc())).first()


def _trips(db, student):
    return db.scalars(select(StudentTrip).where(StudentTrip.student_id == student.id)).all()


def _exceptions(db, kind):
    return db.scalars(select(TransportException).where(TransportException.exception_type == kind)).all()


def _morning_line(start_point=HOME):
    line = Timeline(start=MORNING_NOW - timedelta(minutes=40), position=start_point)
    line.ignition(False)
    line.wait(5)
    return line


def test_enter_and_exit_parked_bus_never_creates_boarding(db, fleet):
    line = _morning_line()
    line.cross("TAG-ARUN", "ENTRY")
    line.stationary(60, ignition=False)
    line.cross("TAG-ARUN", "EXIT")
    _run(db, fleet, fleet["a"], line, MORNING_NOW)

    presence = _presence(db, fleet["arun"])
    assert presence.state == "BOARDING_CANCELLED" and presence.cancelled_count == 1
    assert _trips(db, fleet["arun"]) == []
    raw = db.scalars(select(SensorEvent).where(SensorEvent.source == "DEVICE",
                                               SensorEvent.event_type.in_(("RFID_DETECTED", "IR_ENTRY_DETECTED",
                                                                           "IR_EXIT_DETECTED")))).all()
    assert len(raw) == 4 and all(event.processing_status == "CORRELATED" for event in raw)
    assert len(_exceptions(db, "CANCELLED_PARKED_ENTRY")) == 1


def test_student_staying_inside_is_confirmed_only_after_verified_departure(db, fleet):
    line = _morning_line()
    line.cross("TAG-ARUN", "ENTRY")
    entry_time = line.clock - timedelta(seconds=2)
    line.ignition(True)
    line.stationary(30)
    line.wait(1)
    halfway = Timeline(start=line.clock, position=line.position)
    halfway.gps(30)  # first moving fix: departure not yet verified
    line.events += halfway.events
    _run(db, fleet, fleet["a"], line, MORNING_NOW)
    assert _presence(db, fleet["arun"]).state == "BOARDING_PENDING"

    rest = Timeline(start=line.clock + timedelta(seconds=1), position=line.position)
    rest.drive_to(_offset(HOME, -900, -700))
    _run(db, fleet, fleet["a"], rest, MORNING_NOW)
    presence = _presence(db, fleet["arun"])
    assert presence.state == "BOARDED"
    [trip] = _trips(db, fleet["arun"])
    assert trip.boarding_verification == "CONFIRMED" and trip.direction == "MORNING"
    assert trip.bus_id == fleet["a"].id and trip.is_unexpected_bus is False
    assert abs((trip.boarded_at.replace(tzinfo=UTC) - entry_time).total_seconds()) <= 1


def test_multiple_entries_and_exits_produce_a_single_journey(db, fleet):
    line = _morning_line()
    for _ in range(2):
        line.cross("TAG-ARUN", "ENTRY")
        line.wait(15)
        line.cross("TAG-ARUN", "EXIT", rfid_first=False)
        line.wait(15)
    line.cross("TAG-ARUN", "ENTRY")
    line.ignition(True)
    line.drive_to(_offset(HOME, -900, -700))
    _run(db, fleet, fleet["a"], line, MORNING_NOW)

    presence = _presence(db, fleet["arun"])
    assert (presence.state, presence.entry_count, presence.cancelled_count) == ("BOARDED", 3, 2)
    assert len(_trips(db, fleet["arun"])) == 1


def test_unexpected_bus_is_recorded_without_changing_assignment(db, fleet):
    line = _morning_line()
    line.cross("TAG-ARUN", "ENTRY")
    line.ignition(True)
    line.drive_to(_offset(HOME, -900, -700))
    _run(db, fleet, fleet["b"], line, MORNING_NOW)

    [trip] = _trips(db, fleet["arun"])
    assert trip.bus_id == fleet["b"].id and trip.assigned_bus_id == fleet["a"].id and trip.is_unexpected_bus
    [alert] = _exceptions(db, "UNEXPECTED_BUS")
    assert alert.status == "OPEN" and alert.details["verification"] == "CONFIRMED"
    route = db.get(TransportRoute, db.scalars(select(StudentTransportAssignment.route_id).where(
        StudentTransportAssignment.student_id == fleet["arun"].id)).one())
    assert route.bus_id == fleet["a"].id


def test_two_students_boarding_together_are_both_identified(db, fleet):
    line = _morning_line()
    line.rfid("TAG-ARUN")
    line.rfid("TAG-BALA")
    line.wait(1)
    line.ir("ENTRY")
    line.wait(0.5)
    line.ir("ENTRY")
    line.wait(2)
    line.ignition(True)
    line.drive_to(_offset(HOME, -900, -700))
    _run(db, fleet, fleet["a"], line, MORNING_NOW)
    assert _presence(db, fleet["arun"]).state == "BOARDED"
    assert _presence(db, fleet["bala"]).state == "BOARDED"
    assert _exceptions(db, "IR_WITHOUT_RFID") == []


def test_duplicate_reads_are_not_new_boardings(db, fleet):
    line = _morning_line()
    line.cross("TAG-ARUN", "ENTRY")
    for _ in range(4):
        line.wait(3)
        line.rfid("TAG-ARUN")
    line.wait(30)
    line.gps(0, ignition=False)
    _run(db, fleet, fleet["a"], line, MORNING_NOW)
    presence = _presence(db, fleet["arun"])
    assert presence.entry_count == 1 and presence.state == "BOARDING_PENDING"
    statuses = [e.processing_status for e in db.scalars(select(SensorEvent).where(SensorEvent.event_type == "RFID_DETECTED"))]
    assert statuses.count("DUPLICATE_IGNORED") == 4
    assert len(_exceptions(db, "DUPLICATE_RFID")) == 1


def test_rfid_without_ir_and_ir_without_rfid_are_flagged(db, fleet):
    line = _morning_line()
    line.rfid("TAG-ARUN")
    line.wait(40)
    line.ir("ENTRY")
    line.wait(40)
    line.gps(0, ignition=False)
    _run(db, fleet, fleet["a"], line, MORNING_NOW)
    assert _presence(db, fleet["arun"]) is None
    assert len(_exceptions(db, "RFID_WITHOUT_IR")) == 1
    assert len(_exceptions(db, "IR_WITHOUT_RFID")) == 1


def test_unknown_tag_is_flagged_as_unknown_student(db, fleet):
    line = _morning_line()
    line.rfid("TAG-NOBODY")
    line.wait(1)
    line.ir("ENTRY")
    line.wait(30)
    line.gps(0, ignition=False)
    _run(db, fleet, fleet["a"], line, MORNING_NOW)
    assert db.scalars(select(SensorEvent).where(SensorEvent.event_type == "UNKNOWN_STUDENT")).first() is not None
    assert len(_exceptions(db, "UNKNOWN_RFID")) == 1 and len(_exceptions(db, "IR_WITHOUT_RFID")) == 1


def test_ignition_on_without_movement_does_not_confirm(db, fleet):
    line = _morning_line()
    line.cross("TAG-ARUN", "ENTRY")
    line.ignition(True)
    line.stationary(300)
    _run(db, fleet, fleet["a"], line, MORNING_NOW)
    assert _presence(db, fleet["arun"]).state == "BOARDING_PENDING"
    assert _trips(db, fleet["arun"]) == []
    session = db.scalars(select(BusTripSession)).one()
    assert session.departure_verified_at is None and session.state == "BOARDING_PENDING"


def test_moving_inside_parking_geofence_does_not_confirm(db, fleet):
    line = _morning_line(start_point=SCHOOL)
    line.cross("TAG-ARUN", "ENTRY")
    line.ignition(True)
    for step in range(8):
        line.position = _offset(SCHOOL, 20 * (step % 4), 25 * (step % 3))
        line.wait(15)
        line.gps(12)
    _run(db, fleet, fleet["a"], line, MORNING_NOW)
    assert _presence(db, fleet["arun"]).state == "BOARDING_PENDING"


def test_genuine_morning_trip_drop_at_school_completes(db, fleet):
    line = _morning_line()
    line.cross("TAG-ARUN", "ENTRY")
    line.ignition(True)
    line.drive_to(SCHOOL)
    line.stop()
    line.cross("TAG-ARUN", "EXIT")
    line.ignition(False)
    _run(db, fleet, fleet["a"], line, MORNING_NOW)
    presence = _presence(db, fleet["arun"])
    assert presence.state == "DROP_CONFIRMED"
    [trip] = _trips(db, fleet["arun"])
    assert (trip.status, trip.drop_verification) == ("COMPLETED", "CONFIRMED") and trip.dropped_at is not None
    assert db.scalars(select(BusTripSession)).one().state == "COMPLETED"


def test_evening_drop_at_assigned_home_and_at_wrong_place(db, fleet):
    line = Timeline(start=EVENING_NOW - timedelta(minutes=50), position=SCHOOL)
    line.cross("TAG-ARUN", "ENTRY")
    line.cross("TAG-BALA", "ENTRY")
    line.ignition(True)
    wrong_place = _offset(SCHOOL, 1200, -1500)
    line.drive_to(wrong_place)
    line.stop()
    line.cross("TAG-BALA", "EXIT")
    line.drive_to(HOME)
    line.stop()
    line.cross("TAG-ARUN", "EXIT")
    _run(db, fleet, fleet["a"], line, EVENING_NOW)

    assert _presence(db, fleet["arun"]).state == "DROP_CONFIRMED"
    bala = _presence(db, fleet["bala"])
    assert bala.state == "AWAITING_DROP_VERIFICATION"
    assert _trips(db, fleet["bala"])[0].drop_verification == "NEEDS_REVIEW"
    assert len(_exceptions(db, "UNEXPECTED_DROP_LOCATION")) == 1


def test_exit_while_bus_moving_needs_review(db, fleet):
    line = _morning_line()
    line.cross("TAG-ARUN", "ENTRY")
    line.ignition(True)
    line.drive_to(_offset(HOME, -900, -700))
    line.cross("TAG-ARUN", "EXIT")
    _run(db, fleet, fleet["a"], line, MORNING_NOW)
    assert _presence(db, fleet["arun"]).state == "AWAITING_DROP_VERIFICATION"
    assert len(_exceptions(db, "DROP_WHILE_MOVING")) == 1


def test_offline_batch_replays_correctly_and_is_idempotent(db, fleet):
    line = _morning_line()
    line.cross("TAG-ARUN", "ENTRY")
    line.ignition(True)
    line.drive_to(_offset(HOME, -900, -700))
    later = MORNING_NOW + timedelta(hours=2)
    first = _run(db, fleet, fleet["a"], line, later)
    assert _presence(db, fleet["arun"]).state == "BOARDED"
    assert all(e.is_late_sync for e in db.scalars(select(SensorEvent).where(SensorEvent.source == "DEVICE")))
    again = _run(db, fleet, fleet["a"], line, later)
    assert {r["status"] for r in again} == {"DUPLICATE"} and len(again) == len(first)
    assert len(_trips(db, fleet["arun"])) == 1


# ---------------------------------------------------------------------------- HTTP API


def _register(client, headers, bus_id, code="DEV-HTTP-1"):
    response = client.post("/api/v1/iot/devices", headers=headers, json={"bus_id": str(bus_id), "device_code": code})
    assert response.status_code == 201, response.text
    return {"X-Device-Id": code, "X-Device-Key": response.json()["data"]["api_key"]}


def test_device_api_authentication_validation_and_idempotency(client, db, fleet, admin_a, auth_headers):
    device_headers = _register(client, auth_headers(admin_a.email), fleet["a"].id)
    now = datetime.now(UTC)
    batch = {"events": [
        {"event_id": "evt-1", "event_type": "RFID", "timestamp": now.isoformat(), "tag_id": "TAG-ARUN"},
        {"event_id": "evt-2", "event_type": "IR", "timestamp": (now + timedelta(seconds=1)).isoformat(), "direction": "ENTRY"},
        {"event_id": "evt-3", "event_type": "GPS", "timestamp": (now + timedelta(hours=2)).isoformat(),
         "latitude": 12.9, "longitude": 77.6, "speed_kmh": 0},
    ]}
    assert client.post("/api/v1/iot/events", json=batch,
                       headers={**device_headers, "X-Device-Key": "wrong"}).status_code == 401
    first_response = client.post("/api/v1/iot/events", json=batch, headers=device_headers)
    assert first_response.status_code == 200, first_response.text
    first = first_response.json()["data"]
    assert [r["status"] for r in first["results"]] == ["CORRELATED", "CORRELATED", "REJECTED_FUTURE_TIMESTAMP"]
    again = client.post("/api/v1/iot/events", json=batch, headers=device_headers).json()["data"]
    assert {r["status"] for r in again["results"]} == {"DUPLICATE"}
    bad = client.post("/api/v1/iot/events", headers=device_headers, json={"events": [
        {"event_id": "evt-9", "event_type": "IR", "timestamp": now.isoformat()}]})
    assert bad.status_code == 422


def test_legacy_tap_is_pending_not_boarded(client, db, fleet, admin_a, auth_headers):
    headers = auth_headers(admin_a.email)
    response = client.post("/api/v1/devices/events/rfid", headers=headers, json={
        "bus_id": str(fleet["a"].id), "tag_code": "TAG-ARUN", "event_type": "BOARDING", "reader_id": "R1",
        "door_open": True})
    assert response.status_code == 200, response.text
    assert response.json()["data"]["presence_state"] == "BOARDING_PENDING"
    assert _trips(db, fleet["arun"]) == []


def test_exception_resolution_requires_reason_and_is_audited(client, db, fleet, admin_a, auth_headers):
    line = _morning_line()
    line.rfid("TAG-ARUN")
    line.wait(40)
    line.gps(0, ignition=False)
    _run(db, fleet, fleet["a"], line, MORNING_NOW)
    [exception] = _exceptions(db, "RFID_WITHOUT_IR")
    headers = auth_headers(admin_a.email)
    url = f"/api/v1/monitoring/exceptions/{exception.id}/resolve"
    assert client.post(url, headers=headers, json={"resolution": "RESOLVED", "reason": ""}).status_code == 422
    assert client.post(url, headers=headers, json={"resolution": "RESOLVED",
                                                   "reason": "Reader antenna replaced"}).status_code == 200
    log = db.scalars(select(AuditLog).where(AuditLog.action == "transport.exception.resolve")).one()
    assert log.details["reason"] == "Reader antenna replaced"


def test_simulator_parked_scenario_via_api(client, db, fleet, admin_a, auth_headers):
    headers = auth_headers(admin_a.email)
    response = client.post("/api/v1/monitoring/simulator/parked_enter_exit", headers=headers,
                           json={"student_id": str(fleet["arun"].id)})
    assert response.status_code == 200, response.text
    data = response.json()["data"]
    assert data["outcome"][0]["status"] == "BOARDING_CANCELLED"
    assert db.scalars(select(BusDevice).where(BusDevice.is_simulator.is_(True))).first() is not None
    summary = client.get("/api/v1/monitoring/summary", headers=headers).json()["data"]
    assert summary["confirmed_boardings"] == 0 and summary["cancelled_entries"] == 1
