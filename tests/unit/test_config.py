import pytest
from pydantic import ValidationError

from app.config import Settings

FAKE_SECRET = "FAKE-TEST-ONLY-SECRET-KEY-0123456789-abcdefghij"


def _settings(**overrides) -> Settings:
    values = {"jwt_secret_key": FAKE_SECRET, "database_url": "sqlite://", **overrides}
    return Settings(_env_file=None, **values)


def test_cors_origins_are_parsed_from_comma_separated_string():
    assert _settings(cors_allowed_origins="http://a.example, http://b.example").cors_allowed_origins == [
        "http://a.example", "http://b.example"]


def test_wildcard_cors_origin_is_rejected():
    with pytest.raises(ValidationError):
        _settings(cors_allowed_origins="*")


@pytest.mark.parametrize("secret", ["short", "<CHANGE_ME_GENERATE_A_LONG_RANDOM_SECRET>"])
def test_weak_or_placeholder_jwt_secret_is_rejected(secret):
    with pytest.raises(ValidationError):
        _settings(jwt_secret_key=secret)


def test_production_forces_simulator_off():
    assert _settings(app_env="production", simulator_enabled=True).simulator_enabled is False


def test_database_url_is_built_from_postgres_parts():
    settings = _settings(database_url=None, postgres_password="FAKE-pw/with:special@chars")
    url = settings.sqlalchemy_url
    assert url.drivername == "postgresql+psycopg"
    assert url.password == "FAKE-pw/with:special@chars"
