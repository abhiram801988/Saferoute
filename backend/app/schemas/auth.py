import uuid

from pydantic import BaseModel, ConfigDict, Field

EMAIL_PATTERN = r"^[^@\s]+@[^@\s]+\.[^@\s]+$"


class LoginRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    email: str = Field(min_length=3, max_length=254, pattern=EMAIL_PATTERN, examples=["admin@demo-school.example"])
    password: str = Field(min_length=1, max_length=128)


class RegisterRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    full_name: str = Field(min_length=2, max_length=200)
    email: str = Field(min_length=3, max_length=254, pattern=EMAIL_PATTERN)
    password: str = Field(min_length=8, max_length=128)
    school_code: str = Field(min_length=2, max_length=32)
    school_name: str = Field(min_length=2, max_length=200)
    auth_provider: str | None = Field(default=None, max_length=32)


class RegisterConfirmRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    email: str = Field(min_length=3, max_length=254, pattern=EMAIL_PATTERN)
    code: str = Field(min_length=6, max_length=6, pattern=r"^\d{6}$")


class RegisterResendRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    email: str = Field(min_length=3, max_length=254, pattern=EMAIL_PATTERN)


class ForgotPasswordRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    email: str = Field(min_length=3, max_length=254, pattern=EMAIL_PATTERN)


class ResetPasswordRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    email: str = Field(min_length=3, max_length=254, pattern=EMAIL_PATTERN)
    token: str = Field(min_length=8, max_length=512)
    password: str = Field(min_length=8, max_length=128)


class RefreshRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    refresh_token: str = Field(min_length=20, max_length=256)


class SchoolSummary(BaseModel):
    id: uuid.UUID
    code: str
    name: str
    timezone: str
    is_synthetic: bool


class UserProfile(BaseModel):
    id: uuid.UUID
    email: str
    full_name: str
    roles: list[str]
    school: SchoolSummary


class TokenPair(BaseModel):
    access_token: str
    refresh_token: str
    token_type: str = "bearer"  # noqa: S105 - OAuth2 token type name, not a credential
    expires_in: int = Field(description="Access token lifetime in seconds")
    refresh_expires_in: int = Field(description="Refresh token lifetime in seconds")


class RegistrationRequestResult(BaseModel):
    status: str = "PENDING_VERIFICATION"
    verification_code: str | None = None
    expires_in: int = 60
    message: str = "Verification code sent. Enter it to activate the account."


class RegistrationConfirmResult(TokenPair):
    user: UserProfile
    status: str = "ACTIVE"


class LoginResult(TokenPair):
    user: UserProfile
