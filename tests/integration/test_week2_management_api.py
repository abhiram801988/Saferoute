def test_school_admin_can_list_and_create_students(client, db, school_a, admin_a, auth_headers):
    headers = auth_headers(admin_a.email)

    list_response = client.get("/api/v1/students", headers=headers)
    assert list_response.status_code == 200
    assert list_response.json()["data"]["items"] == []

    create_response = client.post(
        "/api/v1/students",
        headers=headers,
        json={
            "student_code": "ST001",
            "admission_number": "ADM-001",
            "first_name": "Aisha",
            "last_name": "Patel",
            "class_name": "5",
            "section": "A",
        },
    )
    assert create_response.status_code == 201
    payload = create_response.json()["data"]
    assert payload["student_code"] == "ST001"
    assert payload["school_id"] is not None

    refreshed = client.get("/api/v1/students", headers=headers)
    assert refreshed.status_code == 200
    assert refreshed.json()["data"]["total"] == 1


def test_school_admin_can_list_and_create_buses(client, db, school_a, admin_a, auth_headers):
    headers = auth_headers(admin_a.email)

    list_response = client.get("/api/v1/buses", headers=headers)
    assert list_response.status_code == 200
    assert list_response.json()["data"]["items"] == []

    create_response = client.post(
        "/api/v1/buses",
        headers=headers,
        json={
            "bus_code": "B-01",
            "registration_number": "TN-01-AB-1234",
            "seating_capacity": 40,
            "status": "IN_SERVICE",
        },
    )
    assert create_response.status_code == 201
    body = create_response.json()["data"]
    assert body["bus_code"] == "B-01"
    assert body["status"] == "IN_SERVICE"

    refreshed = client.get("/api/v1/buses", headers=headers)
    assert refreshed.status_code == 200
    assert refreshed.json()["data"]["total"] == 1


def test_school_admin_can_link_student_to_parent(client, db, school_a, admin_a, auth_headers):
    headers = auth_headers(admin_a.email)

    student = client.post(
        "/api/v1/students",
        headers=headers,
        json={
            "student_code": "ST010",
            "admission_number": "ADM-010",
            "first_name": "Aisha",
            "last_name": "Patel",
            "class_name": "7",
            "section": "B",
        },
    )
    assert student.status_code == 201
    student_id = student.json()["data"]["id"]

    parent = client.post(
        "/api/v1/parents",
        headers=headers,
        json={
            "full_name": "Ramesh Patel",
            "phone": "+91-99999-12345",
            "email": "ramesh@example.com",
            "address": "12 MG Road, Bengaluru, Karnataka",
            "latitude": 12.9716,
            "longitude": 77.5946,
        },
    )
    assert parent.status_code == 201
    parent_id = parent.json()["data"]["id"]
    assert parent.json()["data"]["address"] == "12 MG Road, Bengaluru, Karnataka"
    assert parent.json()["data"]["latitude"] == 12.9716
    assert parent.json()["data"]["longitude"] == 77.5946

    link = client.post(
        "/api/v1/student-parent-mappings",
        headers=headers,
        json={
            "student_id": student_id,
            "parent_id": parent_id,
            "relationship_type": "GUARDIAN",
            "is_primary": True,
        },
    )
    assert link.status_code == 201
    payload = link.json()["data"]
    assert payload["student_id"] == student_id
    assert payload["parent_id"] == parent_id
    assert payload["is_primary"] is True

    list_response = client.get("/api/v1/student-parent-mappings", headers=headers)
    assert list_response.status_code == 200
    assert list_response.json()["data"]["total"] == 1
    assert list_response.json()["data"]["items"][0]["parent_name"] == "Ramesh Patel"
    assert list_response.json()["data"]["items"][0]["student_name"] == "Aisha Patel"

    details = client.get(f"/api/v1/students/{student_id}/parents", headers=headers)
    assert details.status_code == 200
    assert details.json()["data"]["items"][0]["full_name"] == "Ramesh Patel"
    assert details.json()["data"]["items"][0]["address"] == "12 MG Road, Bengaluru, Karnataka"


def test_school_admin_can_create_parent_with_optional_coordinates(client, db, school_a, admin_a, auth_headers):
    headers = auth_headers(admin_a.email)

    response = client.post(
        "/api/v1/parents",
        headers=headers,
        json={
            "full_name": "Ananya Rao",
            "phone": "+91-90000-77889",
            "email": "ananya@example.com",
            "address": "7th Cross, HSR Layout",
            "latitude": 12.9129,
            "longitude": 77.6441,
        },
    )

    assert response.status_code == 201
    assert response.json()["data"]["address"] == "7th Cross, HSR Layout"
    assert response.json()["data"]["latitude"] == 12.9129
    assert response.json()["data"]["longitude"] == 77.6441


def test_parent_address_requires_city_in_selected_state_and_valid_mobile(client, db, school_a, admin_a, auth_headers):
    headers = auth_headers(admin_a.email)
    base = {"full_name": "Meena Iyer", "address_line": "4 Lake View Road", "state": "Karnataka",
            "city": "Bengaluru", "pincode": "560038", "phone": "+91 98450 12345"}

    for override in ({"city": "SDFGHGFDS"}, {"city": "Chennai"}, {"phone": "123456789"}, {"pincode": "12345"}):
        rejected = client.post("/api/v1/parents", headers=headers, json={**base, **override})
        assert rejected.status_code == 422, override

    created = client.post("/api/v1/parents", headers=headers, json=base)
    assert created.status_code == 201
    assert created.json()["data"]["address"] == "4 Lake View Road, Bengaluru, Karnataka, 560038"


def test_school_admin_can_edit_and_delete_student_and_parent(client, db, school_a, admin_a, auth_headers):
    headers = auth_headers(admin_a.email)

    student = client.post(
        "/api/v1/students",
        headers=headers,
        json={
            "student_code": "ST200",
            "admission_number": "ADM-200",
            "first_name": "Meera",
            "last_name": "Nair",
            "class_name": "9",
            "section": "C",
        },
    )
    assert student.status_code == 201
    student_id = student.json()["data"]["id"]

    updated_student = client.put(
        f"/api/v1/students/{student_id}",
        headers=headers,
        json={
            "student_code": "ST200B",
            "admission_number": "ADM-200B",
            "first_name": "Meera",
            "last_name": "Nair",
            "class_name": "10",
            "section": "C",
            "photo_url": "https://example.com/student.jpg",
        },
    )
    assert updated_student.status_code == 200
    assert updated_student.json()["data"]["class_name"] == "10"
    assert updated_student.json()["data"]["photo_url"] == "https://example.com/student.jpg"

    parent = client.post(
        "/api/v1/parents",
        headers=headers,
        json={
            "full_name": "Kavitha Nair",
            "phone": "+91-91111-22222",
            "email": "kavitha@example.com",
            "address": "22 Residency Road",
            "latitude": 12.995,
            "longitude": 77.600,
        },
    )
    assert parent.status_code == 201
    parent_id = parent.json()["data"]["id"]

    updated_parent = client.put(
        f"/api/v1/parents/{parent_id}",
        headers=headers,
        json={
            "full_name": "Kavitha S. Nair",
            "phone": "+91-91111-33333",
            "email": "kavitha.updated@example.com",
            "address": "22 Residency Road, Bengaluru",
            "latitude": 12.996,
            "longitude": 77.601,
        },
    )
    assert updated_parent.status_code == 200
    assert updated_parent.json()["data"]["full_name"] == "Kavitha S. Nair"
    assert updated_parent.json()["data"]["address"] == "22 Residency Road, Bengaluru"

    delete_student = client.delete(f"/api/v1/students/{student_id}", headers=headers)
    assert delete_student.status_code == 200

    delete_parent = client.delete(f"/api/v1/parents/{parent_id}", headers=headers)
    assert delete_parent.status_code == 200

    list_students = client.get("/api/v1/students", headers=headers)
    assert list_students.status_code == 200
    assert list_students.json()["data"]["items"] == []

    list_parents = client.get("/api/v1/parents", headers=headers)
    assert list_parents.status_code == 200
    assert list_parents.json()["data"]["items"] == []
