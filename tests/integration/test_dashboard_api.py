from app.services.dashboard_service import UNAVAILABLE_METRICS
from tests.factories import make_fleet, make_students, make_user, soft_delete


def test_summary_counts_only_the_callers_school(client, db, school_a, school_b, admin_a, auth_headers):
    """Mandatory scenario 11: an administrator never sees another school's data."""
    make_students(db, school_a, 3, prefix="A")
    make_fleet(db, school_a, buses=2, drivers=1, prefix="A")
    make_students(db, school_b, 7, prefix="B")
    make_fleet(db, school_b, buses=5, drivers=4, prefix="B")

    data = client.get("/api/v1/dashboard/summary", headers=auth_headers(admin_a.email)).json()["data"]

    assert (data["total_students"], data["total_buses"], data["available_drivers"], data["total_parents"]) == (
        3, 2, 1, 1)


def test_soft_deleted_students_are_not_counted(client, db, school_a, admin_a, auth_headers):
    students = make_students(db, school_a, 4)
    soft_delete(db, students[0])
    data = client.get("/api/v1/dashboard/summary", headers=auth_headers(admin_a.email)).json()["data"]
    assert data["total_students"] == 3


def test_metrics_without_data_source_are_null_not_zero(client, admin_a, auth_headers):
    data = client.get("/api/v1/dashboard/summary", headers=auth_headers(admin_a.email)).json()["data"]
    assert data["unavailable_metrics"] == UNAVAILABLE_METRICS
    assert all(data[metric] is None for metric in UNAVAILABLE_METRICS)


def test_transport_manager_can_view_summary(client, db, school_a, auth_headers):
    manager = make_user(db, school_a, "manager@school-a.example", ["TRANSPORT_MANAGER"])
    assert client.get("/api/v1/dashboard/summary", headers=auth_headers(manager.email)).status_code == 200


def test_parent_cannot_view_admin_summary(client, db, school_a, auth_headers):
    parent = make_user(db, school_a, "parent@school-a.example", ["PARENT"])
    response = client.get("/api/v1/dashboard/summary", headers=auth_headers(parent.email))
    assert response.status_code == 403
    assert response.json()["error"]["code"] == "FORBIDDEN"


def test_summary_requires_authentication(client):
    response = client.get("/api/v1/dashboard/summary")
    assert response.status_code == 401
    assert response.json()["success"] is False
