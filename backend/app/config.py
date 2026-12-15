"""Application configuration loaded from environment variables (and the repo-root .env file)."""

from enum import Enum
from functools import lru_cache
from pathlib import Path
from typing import Annotated

from pydantic import Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict
from sqlalchemy.engine import URL

REPO_ROOT = Path(__file__).resolve().parents[2]


class Environment(str, Enum):
    DEVELOPMENT = "development"
    TEST = "test"
    PRODUCTION = "production"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=REPO_ROOT / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_env: Environment = Environment.DEVELOPMENT
    app_name: str = "SafeRoute"

    database_url: str | None = None
    postgres_host: str = "127.0.0.1"
    postgres_port: int = 5432
    postgres_db: str = "saferoute"
    postgres_user: str = "saferoute"
    postgres_password: SecretStr | None = None

    jwt_secret_key: SecretStr
    jwt_algorithm: str = "HS256"
    jwt_issuer: str = "saferoute-api"
    jwt_audience: str = "saferoute-clients"
    access_token_expire_minutes: int = Field(default=15, ge=1, le=60)
    refresh_token_expire_days: int = Field(default=7, ge=1, le=30)
    login_rate_limit_per_minute: int = Field(default=10, ge=1, le=1000)

    smtp_host: str = ""
    smtp_port: int = 587
    smtp_username: str | None = None
    smtp_password: SecretStr | None = None
    smtp_use_tls: bool = True
    smtp_from_email: str = "no-reply@saferoute.local"

    cors_allowed_origins: Annotated[list[str], NoDecode] = Field(default_factory=list)
    simulator_enabled: bool = False
    google_maps_api_key: str = ""

    @field_validator("cors_allowed_origins", mode="before")
    @classmethod
    def _split_origins(cls, value: object) -> object:
        if isinstance(value, str):
            return [item.strip() for item in value.split(",") if item.strip()]
        return value

    @field_validator("cors_allowed_origins")
    @classmethod
    def _reject_wildcard(cls, value: list[str]) -> list[str]:
        if "*" in value:
            raise ValueError("CORS_ALLOWED_ORIGINS must list explicit origins; '*' is not allowed")
        return value

    @field_validator("jwt_secret_key")
    @classmethod
    def _validate_secret(cls, value: SecretStr) -> SecretStr:
        raw = value.get_secret_value()
        if len(raw) < 32 or "CHANGE_ME" in raw:
            raise ValueError("JWT_SECRET_KEY must be a random value of at least 32 characters")
        return value

    @field_validator("jwt_algorithm")
    @classmethod
    def _validate_algorithm(cls, value: str) -> str:
        if value not in {"HS256", "HS384", "HS512"}:
            raise ValueError("JWT_ALGORITHM must be one of HS256, HS384, HS512")
        return value

    @model_validator(mode="after")
    def _production_guards(self) -> "Settings":
        if self.app_env is Environment.PRODUCTION:
            # Simulation endpoints must never be reachable in production.
            self.simulator_enabled = False
        return self

    @property
    def is_production(self) -> bool:
        return self.app_env is Environment.PRODUCTION

    @property
    def sqlalchemy_url(self) -> str | URL:
        if self.database_url:
            if self.database_url.startswith("sqlite:///./"):
                relative_path = self.database_url.removeprefix("sqlite:///./")
                resolved = (REPO_ROOT / relative_path).resolve()
                return f"sqlite:///{resolved.as_posix()}"
            return self.database_url
        if self.postgres_password is None:
            raise ValueError("Set DATABASE_URL or POSTGRES_PASSWORD in the environment")
        return URL.create(
            drivername="postgresql+psycopg",
            username=self.postgres_user,
            password=self.postgres_password.get_secret_value(),
            host=self.postgres_host,
            port=self.postgres_port,
            database=self.postgres_db,
        )


@lru_cache
def get_settings() -> Settings:
    return Settings()  # type: ignore[call-arg]
