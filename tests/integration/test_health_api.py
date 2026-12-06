def test_health_reports_database_status(client):
    response = client.get("/api/v1/health")
    assert response.status_code == 200
    data = response.json()["data"]
    assert data["database"] == "up" and data["status"] == "ok"
    assert data["simulator_enabled"] is False


def test_unknown_route_uses_standard_error_format(client):
    response = client.get("/api/v1/does-not-exist")
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "NOT_FOUND"


def test_admin_frontend_is_served(client):
    assert client.get("/admin/login.html").status_code == 200
    assert client.get("/", follow_redirects=False).headers["location"] == "/admin/"
