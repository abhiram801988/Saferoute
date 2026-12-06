"""Shared pytest fixtures.

Tests run against TEST_DATABASE_URL when set (use PostgreSQL in CI), otherwise a throwaway SQLite file.
Environment variables are set before the app is imported so tests never touch the development database.
"""

import os
import tempfile
import uuid
from collections.abc import Iterator
from pathlib import Path

import pytest

_TMP_DIR = Path(tempfile.mkdtemp(prefix="saferoute-tests-"))
os.environ["APP_ENV"] = "test"
os.environ["DATABASE_URL"] = os.environ.get("TEST_DATABASE_URL") or f"sqlite:///{_TMP_DIR / 'test.db'}"
os.environ["JWT_SECRET_KEY"] = "FAKE-TEST-ONLY-SECRET-KEY-0123456789-abcdefghij"
os.environ["CORS_ALLOWED_ORIGINS"] = "http://testserver"
os.environ["LOGIN_RATE_LIMIT_PER_MINUTE"] = "5"

from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy.orm import Session  # noqa: E402

import app.models  # noqa: E402,F401
from app.core.rate_limit import login_rate_limiter  # noqa: E402
from app.database import Base, get_engine, get_session_factory  # noqa: E402
from app.main import app as fastapi_app  # noqa: E402
from tests.factories import TEST_PASSWORD, make_school, make_user  # noqa: E402


@pytest.fixture(scope="session", autouse=True)
def _schema() -> Iterator[None]:
    engine = get_engine()
    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    yield
    Base.metadata.drop_all(engine)
    engine.dispose()


@pytest.fixture(autouse=True)
def _clean_state() -> Iterator[None]:
    login_rate_limiter.reset()
    yield
    with get_engine().begin() as conn:
        for table in reversed(Base.metadata.sorted_tables):
            conn.execute(table.delete())


@pytest.fixture
def db() -> Iterator[Session]:
    session = get_session_factory()()
    try:
        yield session
    finally:
        session.close()


@pytest.fixture
def client() -> Iterator[TestClient]:
    with TestClient(fastapi_app) as test_client:
        yield test_client


@pytest.fixture
def school_a(db: Session):
    return make_school(db, "TEST-A")


@pytest.fixture
def school_b(db: Session):
    return make_school(db, "TEST-B")


@pytest.fixture
def admin_a(db: Session, school_a):
    return make_user(db, school_a, f"admin-{uuid.uuid4().hex[:6]}@school-a.example", ["SCHOOL_ADMIN"])


@pytest.fixture
def login(client: TestClient):
    def _login(email: str, password: str = TEST_PASSWORD) -> dict:
        response = client.post("/api/v1/auth/login", json={"email": email, "password": password})
        assert response.status_code == 200, response.text
        return response.json()["data"]

    return _login


@pytest.fixture
def auth_headers(login):
    def _headers(email: str) -> dict[str, str]:
        return {"Authorization": f"Bearer {login(email)['access_token']}"}

    return _headers
