from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import select

from app.models import AuditLog, RefreshToken
from app.services import auth_service
from tests.factories import TEST_PASSWORD, make_user


def test_login_returns_standard_envelope_and_tokens(client, admin_a):
    response = client.post("/api/v1/auth/login", json={"email": admin_a.email, "password": TEST_PASSWORD})
    assert response.status_code == 200
    body = response.json()
    assert body["success"] is True and body["request_id"]
    assert body["data"]["token_type"] == "bearer"
    assert body["data"]["user"]["roles"] == ["SCHOOL_ADMIN"]
    assert response.headers["Cache-Control"] == "no-store"


def test_register_request_updates_pending_verification_and_confirm_activates_account(client):
    payload = {
        "full_name": "Asha Raman",
        "email": "asha@northview.example",
        "password": "StrongPass123!",
        "school_code": "NORTHVIEW",
        "school_name": "Northview Academy",
    }
    send = client.post("/api/v1/auth/register-request", json=payload)
    assert send.status_code == 200
    body = send.json()
    assert body["success"] is True
    assert body["data"]["status"] == "PENDING_VERIFICATION"
    code = body["data"]["verification_code"]
    assert code.isdigit() and len(code) == 6

    confirm = client.post("/api/v1/auth/register-confirm", json={"email": payload["email"], "code": code})
    assert confirm.status_code == 200
    data = confirm.json()["data"]
    assert data["status"] == "ACTIVE"
    assert data["user"]["email"] == payload["email"]
    assert "access_token" in data
    assert "refresh_token" in data


def test_register_code_expires_after_60_seconds_and_can_be_resent(client):
    payload = {
        "full_name": "Asha Raman",
        "email": "resend@northview.example",
        "password": "StrongPass123!",
        "school_code": "NORTHVIEW",
        "school_name": "Northview Academy",
    }

    first = client.post("/api/v1/auth/register-request", json=payload)
    assert first.status_code == 200
    first_code = first.json()["data"]["verification_code"]

    auth_service._PENDING_VERIFICATION_CODES[payload["email"].lower()]["expires_at"] = datetime.now(UTC) - timedelta(seconds=1)
    expired = client.post("/api/v1/auth/register-confirm", json={"email": payload["email"], "code": first_code})
    assert expired.status_code == 400
    assert expired.json()["error"]["code"] == "VERIFICATION_CODE_EXPIRED"

    resend = client.post("/api/v1/auth/register-resend", json={"email": payload["email"]})
    assert resend.status_code == 200
    data = resend.json()["data"]
    assert data["status"] == "PENDING_VERIFICATION"
    assert data["expires_in"] == 60
    assert data["verification_code"].isdigit() and len(data["verification_code"]) == 6
    assert data["verification_code"] != first_code


def test_forgot_password_is_generic_for_unknown_or_known_emails(client):
    for email in ["asha@northview.example", "missing@northview.example"]:
        response = client.post("/api/v1/auth/forgot-password", json={"email": email})
        assert response.status_code == 200
        body = response.json()
        assert body["success"] is True
        assert "If the account exists" in body["message"]


def test_email_login_is_case_insensitive(login, admin_a):
    assert login(admin_a.email.upper())["user"]["email"] == admin_a.email


@pytest.mark.parametrize("use_known_email", [True, False], ids=["wrong-password", "unknown-email"])
def test_failed_login_returns_same_generic_error(client, admin_a, use_known_email):
    email = admin_a.email if use_known_email else "nobody@school-a.example"
    response = client.post("/api/v1/auth/login", json={"email": email, "password": "FAKE-wrong-password"})
    assert response.status_code == 401
    assert response.json()["error"] == {"code": "INVALID_CREDENTIALS", "message": "Invalid email or password",
                                        "details": []}


def test_inactive_user_cannot_log_in(client, db, school_a):
    user = make_user(db, school_a, "inactive@school-a.example", ["SCHOOL_ADMIN"], active=False)
    response = client.post("/api/v1/auth/login", json={"email": user.email, "password": TEST_PASSWORD})
    assert response.status_code == 401


def test_me_requires_a_valid_token(client, auth_headers, admin_a):
    assert client.get("/api/v1/auth/me").status_code == 401
    assert client.get("/api/v1/auth/me", headers={"Authorization": "Bearer not-a-jwt"}).status_code == 401
    response = client.get("/api/v1/auth/me", headers=auth_headers(admin_a.email))
    assert response.status_code == 200
    assert response.json()["data"]["school"]["code"] == "TEST-A"


def test_refresh_rotates_token_and_old_token_stops_working(client, login, admin_a):
    first = login(admin_a.email)
    rotated = client.post("/api/v1/auth/refresh", json={"refresh_token": first["refresh_token"]})
    assert rotated.status_code == 200
    second = rotated.json()["data"]
    assert second["refresh_token"] != first["refresh_token"]

    reused = client.post("/api/v1/auth/refresh", json={"refresh_token": first["refresh_token"]})
    assert reused.status_code == 401


def test_refresh_token_reuse_revokes_the_whole_session_family(client, db, login, admin_a):
    first = login(admin_a.email)
    second = client.post("/api/v1/auth/refresh", json={"refresh_token": first["refresh_token"]}).json()["data"]

    client.post("/api/v1/auth/refresh", json={"refresh_token": first["refresh_token"]})  # replay of stolen token

    assert client.post("/api/v1/auth/refresh", json={"refresh_token": second["refresh_token"]}).status_code == 401
    actions = db.scalars(select(AuditLog.action)).all()
    assert "auth.refresh_reuse_detected" in actions


def test_logout_revokes_refresh_token(client, login, admin_a):
    tokens = login(admin_a.email)
    headers = {"Authorization": f"Bearer {tokens['access_token']}"}
    response = client.post("/api/v1/auth/logout", json={"refresh_token": tokens["refresh_token"]}, headers=headers)
    assert response.status_code == 200
    assert client.post("/api/v1/auth/refresh", json={"refresh_token": tokens["refresh_token"]}).status_code == 401


def test_refresh_tokens_are_stored_hashed(db, login, admin_a):
    raw = login(admin_a.email)["refresh_token"]
    stored = db.scalars(select(RefreshToken.token_hash)).all()
    assert stored and raw not in stored


def test_login_attempts_are_audited_without_secrets(client, db, admin_a):
    client.post("/api/v1/auth/login", json={"email": admin_a.email, "password": "FAKE-wrong-password"})
    client.post("/api/v1/auth/login", json={"email": admin_a.email, "password": TEST_PASSWORD})
    logs = db.scalars(select(AuditLog).where(AuditLog.action == "auth.login")).all()
    assert sorted(log.outcome for log in logs) == ["FAILURE", "SUCCESS"]
    for log in logs:
        assert TEST_PASSWORD not in str(log.details) and "FAKE-wrong-password" not in str(log.details)


def test_login_is_rate_limited(client, admin_a):
    statuses = [
        client.post("/api/v1/auth/login", json={"email": admin_a.email, "password": "FAKE-wrong"}).status_code
        for _ in range(6)
    ]
    assert statuses[:5] == [401] * 5
    assert statuses[5] == 429


@pytest.mark.parametrize(
    "payload",
    [{}, {"email": "not-an-email", "password": "x"}, {"email": "a@b.example", "password": ""},
     {"email": "a@b.example", "password": "x", "role": "SCHOOL_ADMIN"}],
    ids=["empty", "bad-email", "empty-password", "extra-field"],
)
def test_login_validation_errors_use_standard_format(client, payload):
    response = client.post("/api/v1/auth/login", json=payload)
    assert response.status_code == 422
    body = response.json()
    assert body["success"] is False and body["error"]["code"] == "VALIDATION_ERROR" and body["error"]["details"]
