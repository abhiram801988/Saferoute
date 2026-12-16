from datetime import UTC, date, datetime, time, timedelta

from app.models import (
    Bus,
    Driver,
    Parent,
    RfidTag,
    Student,
    StudentParentMapping,
    StudentTransportAssignment,
    StudentTrip,
    TransportRoute,
)
from tests.factories import make_user


def _setup(db, school):
    bus = Bus(school_id=school.id, bus_code="B-11", registration_number="KA01SR1111", seating_capacity=40)
    driver = Driver(school_id=school.id, employee_code="DRV-X", full_name="Ravi Synthetic", phone="+91 98450 11111",
                    licence_number="DL-X", licence_expiry_date=date(2030, 1, 1))
    student = Student(school_id=school.id, student_code="ST-501", admission_number="ADM-501", first_name="Meera",
                      last_name="Iyer", class_name="4", section="B")
    parent = Parent(school_id=school.id, full_name="Lakshmi Iyer", phone="+91 98450 22222", email="lakshmi@example.com",
                    address="4 Lake View Road, Bengaluru", latitude=12.93, longitude=77.62)
    db.add_all([bus, driver, student, parent])
    db.flush()
    route = TransportRoute(school_id=school.id, route_code="R-77", name="Lake View", bus_id=bus.id, driver_id=driver.id,
                           attendant_name="Fatima")
    db.add(route)
    db.flush()
    db.add_all([
        StudentParentMapping(school_id=school.id, student_id=student.id, parent_id=parent.id,
                             relationship_type="MOTHER", is_primary=True),
        StudentTransportAssignment(school_id=school.id, student_id=student.id, route_id=route.id, stop_name="Lake View",
                                   pickup_location=parent.address, pickup_latitude=12.93, pickup_longitude=77.62,
                                   pickup_time=time(7, 20), drop_location=parent.address, drop_time=time(16, 0)),
        RfidTag(school_id=school.id, student_id=student.id, tag_code="TAG-501"),
    ])
    db.commit()
    return bus, student, route


def test_search_matches_parent_mobile_and_bus_and_filters_by_status(client, db, school_a, admin_a, auth_headers):
    _, student, _ = _setup(db, school_a)
    headers = auth_headers(admin_a.email)

    for query in ("98450 22222", "Lakshmi", "B-11", "R-77", "ADM-501"):
        result = client.get("/api/v1/students/search", params={"q": query}, headers=headers).json()["data"]
        assert [item["id"] for item in result["items"]] == [str(student.id)], query

    row = client.get("/api/v1/students/search", params={"q": "Meera"}, headers=headers).json()["data"]["items"][0]
    assert row["bus_code"] == "B-11" and row["parent_name"] == "Lakshmi Iyer"
    assert row["attendance_status"] == "NOT_MARKED" and row["transport_status"] == "NOT_YET_BOARDED"
    assert client.get("/api/v1/students/search", params={"filter": "absent"}, headers=headers).json()["data"]["total"] == 0
    assert client.get("/api/v1/students/search", params={"filter": "not_boarded"},
                      headers=headers).json()["data"]["total"] == 1


def test_tap_on_parked_bus_is_pending_and_never_marks_student_present(client, db, school_a, admin_a, auth_headers):
    bus, student, _ = _setup(db, school_a)
    headers = auth_headers(admin_a.email)

    scan = client.post("/api/v1/devices/events/rfid", headers=headers, json={
        "bus_id": str(bus.id), "tag_code": "TAG-501", "event_type": "BOARDING", "reader_id": "R1", "door_open": True})
    assert scan.status_code == 200, scan.text
    assert db.query(StudentTrip).filter_by(student_id=student.id).count() == 0

    profile = client.get(f"/api/v1/students/{student.id}/profile", headers=headers).json()["data"]
    assert profile["attendance_today"]["status"] == "NOT_MARKED"
    assert profile["transport_status"] == "NOT_YET_BOARDED"
    assert profile["transport"]["driver"]["full_name"] == "Ravi Synthetic"
    assert profile["parent_summary"]["mother_name"] == "Lakshmi Iyer"
    assert profile["live"]["available"] is False

    marked = client.put(f"/api/v1/students/{student.id}/attendance", headers=headers,
                        json={"status": "PRESENT", "arrival_time": "08:25"})
    assert marked.status_code == 200, marked.text
    assert client.get(f"/api/v1/students/{student.id}/profile",
                      headers=headers).json()["data"]["attendance_today"]["status"] == "PRESENT"

    future = (date.today() + timedelta(days=3)).isoformat()
    assert client.put(f"/api/v1/students/{student.id}/attendance", headers=headers,
                      json={"status": "ABSENT", "attendance_date": future}).status_code == 422


def test_travel_history_filters_and_flags_exceptions(client, db, school_a, admin_a, auth_headers):
    bus, student, route = _setup(db, school_a)
    today = date.today()
    boarded = datetime.combine(today - timedelta(days=2), time(2, 0), tzinfo=UTC)
    db.add_all([
        StudentTrip(school_id=school_a.id, student_id=student.id, trip_date=today - timedelta(days=2), direction="MORNING",
                    bus_id=bus.id, route_id=route.id, status="COMPLETED", boarded_at=boarded,
                    dropped_at=boarded + timedelta(minutes=40), source="RFID"),
        StudentTrip(school_id=school_a.id, student_id=student.id, trip_date=today - timedelta(days=2), direction="EVENING",
                    bus_id=bus.id, route_id=route.id, status="COMPLETED", boarded_at=boarded + timedelta(hours=8),
                    dropped_at=boarded + timedelta(hours=8, minutes=30), handover_confirmed=False, source="RFID"),
        StudentTrip(school_id=school_a.id, student_id=student.id, trip_date=today - timedelta(days=5), direction="MORNING",
                    bus_id=bus.id, route_id=route.id, status="MISSED", source="RFID"),
    ])
    db.commit()
    headers = auth_headers(admin_a.email)
    url = f"/api/v1/students/{student.id}/trips"

    everything = client.get(url, headers=headers).json()["data"]
    assert everything["total"] == 3
    assert everything["items"][0]["boarded_at"].startswith((today - timedelta(days=2)).isoformat())
    assert everything["exceptions"] == {"missed_boarding": 1, "missing_drop_confirmation": 1}
    recent = client.get(url, params={"date_from": (today - timedelta(days=3)).isoformat()}, headers=headers).json()["data"]
    assert recent["total"] == 2
    assert client.get(url, params={"direction": "EVENING"}, headers=headers).json()["data"]["total"] == 1
    assert client.get(url, params={"exception": "missed_boarding"}, headers=headers).json()["data"]["total"] == 1
    assert client.get(url, params={"bus_code": "B-99"}, headers=headers).json()["data"]["total"] == 0

    evening_id = next(item["id"] for item in everything["items"] if item["direction"] == "EVENING")
    confirmed = client.post(f"{url}/{evening_id}/handover", headers=headers, json={"handover_to": "Lakshmi Iyer"})
    assert confirmed.status_code == 200 and confirmed.json()["data"]["missing_drop_confirmation"] is False


def test_profile_is_admin_only_and_school_scoped(client, db, school_a, school_b, admin_a, auth_headers):
    _, student, _ = _setup(db, school_a)
    parent_user = make_user(db, school_a, "parent-only@school-a.example", ["PARENT"])
    admin_b = make_user(db, school_b, "admin@school-b.example", ["SCHOOL_ADMIN"])

    assert client.get(f"/api/v1/students/{student.id}/profile",
                      headers=auth_headers(parent_user.email)).status_code == 403
    assert client.get(f"/api/v1/students/{student.id}/profile",
                      headers=auth_headers(admin_b.email)).status_code == 404
    assert client.get("/api/v1/students/search", params={"q": "Meera"},
                      headers=auth_headers(admin_b.email)).json()["data"]["total"] == 0
