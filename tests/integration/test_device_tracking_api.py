from datetime import UTC, datetime

from app.models import Bus, RfidTag, Student


def test_gps_event_records_latest_bus_location(client, db, school_a, admin_a, login):
    bus = Bus(school_id=school_a.id, bus_code="B-07", registration_number="KA09AB1234", seating_capacity=40)
    db.add(bus)
    db.commit()
    db.refresh(bus)

    headers = {"Authorization": f"Bearer {login(admin_a.email)['access_token']}"}
    response = client.post(
        "/api/v1/devices/events/gps",
        headers=headers,
        json={
            "bus_id": str(bus.id),
            "latitude": 12.9716,
            "longitude": 77.5946,
            "speed_kmh": 32,
            "heading": 120,
            "gps_timestamp": datetime.now(UTC).isoformat(),
        },
    )

    assert response.status_code == 200, response.text
    data = response.json()["data"]
    assert data["bus_id"] == str(bus.id)
    assert data["status"] == "location_updated"
    assert data["location"]["latitude"] == 12.9716
    assert data["location"]["longitude"] == 77.5946


def test_rfid_event_confirms_student_boarding_and_exit(client, db, school_a, admin_a, login):
    bus = Bus(school_id=school_a.id, bus_code="B-09", registration_number="KA09AB5678", seating_capacity=40)
    student = Student(
        school_id=school_a.id,
        student_code="ST-014",
        admission_number="ADM-014",
        first_name="Aarav",
        last_name="Rao",
        class_name="5",
        section="B",
    )
    db.add_all([bus, student])
    db.commit()
    db.refresh(bus)
    db.refresh(student)

    tag_code = "TAG-014"
    db.add_all([
        RfidTag(school_id=school_a.id, student_id=student.id, tag_code=tag_code),
    ])
    db.commit()

    headers = {"Authorization": f"Bearer {login(admin_a.email)['access_token']}"}
    boarding = client.post(
        "/api/v1/devices/events/rfid",
        headers=headers,
        json={
            "bus_id": str(bus.id),
            "tag_code": tag_code,
            "event_type": "BOARDING",
            "reader_id": "RFID-DOOR-1",
            "door_open": True,
        },
    )
    assert boarding.status_code == 200, boarding.text
    boarding_data = boarding.json()["data"]
    assert boarding_data["student_id"] == str(student.id)
    # A tap on a parked bus is only an entry: boarding waits for a verified departure.
    assert boarding_data["journey_status"] == "BOARDING_PENDING"
    assert boarding_data["presence_state"] == "BOARDING_PENDING"

    exit_event = client.post(
        "/api/v1/devices/events/rfid",
        headers=headers,
        json={
            "bus_id": str(bus.id),
            "tag_code": tag_code,
            "event_type": "EXIT",
            "reader_id": "RFID-DOOR-1",
            "door_open": False,
        },
    )
    assert exit_event.status_code == 200, exit_event.text
    exit_data = exit_event.json()["data"]
    assert exit_data["presence_state"] == "BOARDING_CANCELLED"
    assert exit_data["journey_status"] == "WAITING_FOR_PICKUP"
