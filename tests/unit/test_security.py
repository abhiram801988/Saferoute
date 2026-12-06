import uuid
from datetime import UTC, datetime, timedelta

import jwt
import pytest

from app.config import get_settings
from app.core import security


def test_password_hash_roundtrip():
    hashed = security.hash_password("FAKE-password-1")
    assert hashed != "FAKE-password-1"
    assert security.verify_password("FAKE-password-1", hashed)
    assert not security.verify_password("wrong", hashed)


def test_password_over_bcrypt_limit_is_rejected():
    with pytest.raises(ValueError):
        security.hash_password("x" * 73)
    assert security.verify_password("x" * 73, security.hash_password("x" * 72)) is False


def test_verify_password_without_hash_returns_false():
    assert security.verify_password("anything", None) is False


def test_access_token_roundtrip_contains_tenant_and_roles():
    user_id, school_id = uuid.uuid4(), uuid.uuid4()
    token, expires_in = security.create_access_token(user_id=user_id, school_id=school_id, roles=["SCHOOL_ADMIN"])
    payload = security.decode_access_token(token)
    assert payload["sub"] == str(user_id)
    assert payload["school_id"] == str(school_id)
    assert payload["roles"] == ["SCHOOL_ADMIN"]
    assert expires_in == get_settings().access_token_expire_minutes * 60


def _encode(claims: dict, *, key: str | None = None, algorithm: str = "HS256") -> str:
    settings = get_settings()
    now = datetime.now(UTC)
    base = {"sub": str(uuid.uuid4()), "school_id": str(uuid.uuid4()), "type": "access", "iat": now,
            "exp": now + timedelta(minutes=5), "iss": settings.jwt_issuer, "aud": settings.jwt_audience}
    base.update(claims)
    return jwt.encode(base, key or settings.jwt_secret_key.get_secret_value(), algorithm=algorithm)


@pytest.mark.parametrize(
    "claims",
    [
        {"aud": "someone-else"},
        {"iss": "attacker"},
        {"type": "refresh"},
        {"exp": datetime.now(UTC) - timedelta(seconds=1)},
    ],
    ids=["wrong-audience", "wrong-issuer", "wrong-type", "expired"],
)
def test_invalid_access_tokens_are_rejected(claims):
    with pytest.raises(jwt.PyJWTError):
        security.decode_access_token(_encode(claims))


def test_token_signed_with_other_key_is_rejected():
    with pytest.raises(jwt.PyJWTError):
        security.decode_access_token(_encode({}, key="FAKE-attacker-key-that-is-long-enough-000"))


def test_unsigned_alg_none_token_is_rejected():
    with pytest.raises(jwt.PyJWTError):
        security.decode_access_token(_encode({}, key="", algorithm="none"))


def test_refresh_tokens_are_random_and_hashed():
    first, second = security.generate_refresh_token(), security.generate_refresh_token()
    assert first != second and len(first) >= 48
    assert security.hash_token(first) != first and len(security.hash_token(first)) == 64
