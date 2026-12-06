from datetime import UTC, datetime, timedelta

import jwt

from app.config import get_settings
from app.core.security import create_access_token


def test_security_headers_are_set(client):
    response = client.get("/api/v1/health")
    assert response.headers["X-Content-Type-Options"] == "nosniff"
    assert response.headers["X-Frame-Options"] == "DENY"
    assert response.headers["X-Request-ID"]


def test_admin_pages_have_content_security_policy(client):
    csp = client.get("/admin/index.html").headers["Content-Security-Policy"]
    assert "default-src 'self'" in csp and "frame-ancestors 'none'" in csp and "unsafe-inline" not in csp


def test_untrusted_request_id_is_replaced(client):
    response = client.get("/api/v1/health", headers={"X-Request-ID": "<script>alert(1)</script>"})
    assert response.headers["X-Request-ID"] != "<script>alert(1)</script>"


def test_cors_rejects_unlisted_origin(client):
    response = client.options("/api/v1/auth/login", headers={
        "Origin": "https://evil.example", "Access-Control-Request-Method": "POST"})
    assert "access-control-allow-origin" not in response.headers


def test_token_with_tampered_school_claim_is_rejected(client, admin_a, school_b):
    """A valid signature is not enough: the token's school must match the user's school."""
    token, _ = create_access_token(user_id=admin_a.id, school_id=school_b.id, roles=["SCHOOL_ADMIN"])
    response = client.get("/api/v1/dashboard/summary", headers={"Authorization": f"Bearer {token}"})
    assert response.status_code == 401


def test_expired_access_token_is_rejected(client, admin_a):
    settings = get_settings()
    now = datetime.now(UTC)
    token = jwt.encode({"sub": str(admin_a.id), "school_id": str(admin_a.school_id), "type": "access",
                        "roles": ["SCHOOL_ADMIN"], "iss": settings.jwt_issuer, "aud": settings.jwt_audience,
                        "iat": now - timedelta(hours=1), "exp": now - timedelta(minutes=1)},
                       settings.jwt_secret_key.get_secret_value(), algorithm="HS256")
    assert client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {token}"}).status_code == 401


def test_errors_do_not_leak_internals(client):
    body = client.post("/api/v1/auth/login", content=b"{not json", headers={"Content-Type": "application/json"}).text
    assert "Traceback" not in body and "sqlalchemy" not in body.lower()
