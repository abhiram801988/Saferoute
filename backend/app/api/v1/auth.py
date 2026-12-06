from typing import Annotated

from fastapi import APIRouter, Depends, Request

from app.config import get_settings
from app.core.deps import CurrentUser, DbSession
from app.core.errors import ApiError
from app.core.rate_limit import login_rate_limiter
from app.core.responses import ERROR_RESPONSES, SuccessResponse, ok
from app.schemas.auth import (
    ForgotPasswordRequest,
    LoginRequest,
    LoginResult,
    RefreshRequest,
    RegisterConfirmRequest,
    RegisterRequest,
    RegisterResendRequest,
    RegistrationConfirmResult,
    RegistrationRequestResult,
    ResetPasswordRequest,
    TokenPair,
    UserProfile,
)
from app.services import auth_service

router = APIRouter(prefix="/auth", tags=["Authentication"])


def _rate_limit_login(request: Request) -> None:
    client = request.client.host if request.client else "unknown"
    if not login_rate_limiter.allow(f"login:{client}", get_settings().login_rate_limit_per_minute):
        raise ApiError(429, "TOO_MANY_REQUESTS", "Too many login attempts. Try again in a minute.",
                       headers={"Retry-After": "60"})


@router.post("/login", response_model=SuccessResponse[LoginResult], responses=ERROR_RESPONSES,
             summary="Log in with email and password")
def login(request: Request, body: LoginRequest, db: DbSession,
          _: Annotated[None, Depends(_rate_limit_login)]) -> dict:
    result = auth_service.login(db, request, body.email, body.password)
    return ok(request, result, "Login successful")


@router.post("/register-request", response_model=SuccessResponse[RegistrationRequestResult], responses=ERROR_RESPONSES,
             summary="Create a school admin account and send a six-digit verification code")
def register_request(request: Request, body: RegisterRequest, db: DbSession) -> dict:
    result = auth_service.register_request(
        db,
        request,
        full_name=body.full_name,
        email=body.email,
        password=body.password,
        school_code=body.school_code,
        school_name=body.school_name,
        auth_provider=body.auth_provider,
    )
    return ok(request, result, "Verification code sent. Enter it to activate your account.")


@router.post("/register-confirm", response_model=SuccessResponse[RegistrationConfirmResult], responses=ERROR_RESPONSES,
             summary="Verify a registration code and activate the account")
def register_confirm(request: Request, body: RegisterConfirmRequest, db: DbSession) -> dict:
    result = auth_service.register_confirm(db, request, email=body.email, code=body.code)
    return ok(request, result, "Account verified and ready to sign in.")


@router.post("/register-resend", response_model=SuccessResponse[RegistrationRequestResult], responses=ERROR_RESPONSES,
             summary="Send a new verification code for an unverified account")
def register_resend(request: Request, body: RegisterResendRequest, db: DbSession) -> dict:
    result = auth_service.register_resend(db, request, email=body.email)
    return ok(request, result, "A new verification code has been sent to your email.")


@router.post("/forgot-password", response_model=SuccessResponse[None], responses=ERROR_RESPONSES,
             summary="Request a password reset email for a known or unknown account")
def forgot_password(request: Request, body: ForgotPasswordRequest, db: DbSession) -> dict:
    auth_service.forgot_password(db, request, body.email)
    return ok(request, None, "If the account exists for this email, a reset link has been sent.")


@router.post("/reset-password", response_model=SuccessResponse[None], responses=ERROR_RESPONSES,
             summary="Reset a password using a one-time token")
def reset_password(request: Request, body: ResetPasswordRequest, db: DbSession) -> dict:
    auth_service.reset_password(db, request, email=body.email, token=body.token, password=body.password)
    return ok(request, None, "Your password has been updated.")


@router.post("/refresh", response_model=SuccessResponse[TokenPair], responses=ERROR_RESPONSES,
             summary="Exchange a refresh token for a new token pair (rotation)")
def refresh(request: Request, body: RefreshRequest, db: DbSession) -> dict:
    return ok(request, auth_service.refresh(db, request, body.refresh_token), "Token refreshed")


@router.post("/logout", response_model=SuccessResponse[None], responses=ERROR_RESPONSES,
             summary="Revoke the current refresh-token session")
def logout(request: Request, body: RefreshRequest, db: DbSession, user: CurrentUser) -> dict:
    auth_service.logout(db, request, user, body.refresh_token)
    return ok(request, None, "Logged out")


@router.get("/me", response_model=SuccessResponse[UserProfile], responses=ERROR_RESPONSES,
            summary="Current user profile")
def me(request: Request, db: DbSession, user: CurrentUser) -> dict:
    return ok(request, auth_service.build_profile(db, user))
