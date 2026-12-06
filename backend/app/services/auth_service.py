"""Login, registration, password recovery and token lifecycle helpers."""

import uuid
from datetime import UTC, datetime, timedelta

from fastapi import Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.core import security
from app.core.errors import ApiError, unauthorized
from app.models import RefreshToken, Role, School, User
from app.repositories import user_repository
from app.services import audit_service
from app.services.email_service import send_verification_email

INVALID_CREDENTIALS = "Invalid email or password"
INVALID_REFRESH = "Refresh token is invalid or expired"
VERIFICATION_CODE_TTL_SECONDS = 60
_PENDING_VERIFICATION_CODES: dict[str, dict[str, object]] = {}


def _new_verification_record() -> dict[str, object]:
    return {
        "code": f"{uuid.uuid4().int % 1000000:06d}",
        "expires_at": datetime.now(UTC) + timedelta(seconds=VERIFICATION_CODE_TTL_SECONDS),
    }


def _pending_verification_for(email: str) -> dict[str, object] | None:
    normalized_email = email.lower().strip()
    record = _PENDING_VERIFICATION_CODES.get(normalized_email)
    if record is None:
        return None
    expires_at = record.get("expires_at")
    if isinstance(expires_at, datetime) and expires_at <= datetime.now(UTC):
        _PENDING_VERIFICATION_CODES.pop(normalized_email, None)
        return None
    return record


def _normalize_school_code(code: str) -> str:
    return code.strip().upper()


def _ensure_school(db: Session, code: str, name: str) -> School:
    normalized = _normalize_school_code(code)
    school = user_repository.get_school_by_code(db, normalized)
    if school is not None:
        return school
    school = School(code=normalized, name=name.strip(), is_synthetic=False)
    db.add(school)
    db.flush()
    return school


def _as_utc(value: datetime) -> datetime:
    return value if value.tzinfo else value.replace(tzinfo=UTC)


def build_profile(db: Session, user: User) -> dict:
    school = user_repository.get_school(db, user.school_id)
    if school is None:
        raise unauthorized()
    return {
        "id": user.id,
        "email": user.email,
        "full_name": user.full_name,
        "roles": user.role_names,
        "school": {
            "id": school.id,
            "code": school.code,
            "name": school.name,
            "timezone": school.timezone,
            "is_synthetic": school.is_synthetic,
        },
    }


def _issue_tokens(db: Session, user: User, request: Request, family_id: uuid.UUID) -> tuple[dict, RefreshToken]:
    settings = get_settings()
    access_token, expires_in = security.create_access_token(
        user_id=user.id, school_id=user.school_id, roles=user.role_names
    )
    raw_refresh = security.generate_refresh_token()
    refresh_lifetime = timedelta(days=settings.refresh_token_expire_days)
    record = RefreshToken(
        id=uuid.uuid4(),
        user_id=user.id,
        family_id=family_id,
        token_hash=security.hash_token(raw_refresh),
        expires_at=datetime.now(UTC) + refresh_lifetime,
        user_agent=(request.headers.get("user-agent") or "")[:255] or None,
    )
    db.add(record)
    tokens = {
        "access_token": access_token,
        "refresh_token": raw_refresh,
        "token_type": "bearer",
        "expires_in": expires_in,
        "refresh_expires_in": int(refresh_lifetime.total_seconds()),
    }
    return tokens, record


def login(db: Session, request: Request, email: str, password: str) -> dict:
    user = user_repository.get_active_user_by_email(db, email)
    school = user_repository.get_school(db, user.school_id) if user else None
    valid = security.verify_password(password, user.password_hash if user else None)

    if not user or not valid or school is None or not school.is_active:
        audit_service.record(
            db, action="auth.login", outcome="FAILURE", request=request,
            school_id=user.school_id if user else None,
            actor_user_id=user.id if user else None,
        )
        db.commit()
        raise ApiError(401, "INVALID_CREDENTIALS", INVALID_CREDENTIALS, headers={"WWW-Authenticate": "Bearer"})

    tokens, _ = _issue_tokens(db, user, request, family_id=uuid.uuid4())
    user.last_login_at = datetime.now(UTC)
    audit_service.record(db, action="auth.login", outcome="SUCCESS", request=request,
                         school_id=user.school_id, actor_user_id=user.id)
    db.commit()
    return {**tokens, "user": build_profile(db, user)}


def register_request(db: Session, request: Request, *, full_name: str, email: str, password: str,
                    school_code: str, school_name: str, auth_provider: str | None = None) -> dict:
    normalized_email = email.lower().strip()

    existing = db.scalars(
        select(User).where(User.email == normalized_email, User.deleted_at.is_(None))
    ).first()
    if existing is not None and existing.is_active:
        raise ApiError(409, "USER_EXISTS", "An account with this email already exists.")

    school = _ensure_school(db, school_code, school_name)
    role = db.query(Role).filter(Role.name == "SCHOOL_ADMIN").first()
    if role is None:
        role = Role(name="SCHOOL_ADMIN", description="School administrator")
        db.add(role)
        db.flush()

    pending = _new_verification_record()
    verification_code = str(pending["code"])
    if existing is None:
        user = User(
            school_id=school.id,
            email=normalized_email,
            full_name=full_name.strip(),
            password_hash=security.hash_password(password),
            is_active=False,
        )
        user.roles.append(role)
        db.add(user)
        db.flush()
    else:
        existing.school_id = school.id
        existing.full_name = full_name.strip()
        existing.password_hash = security.hash_password(password)
        existing.is_active = False
        user = existing
        if role not in user.roles:
            user.roles.append(role)

    _PENDING_VERIFICATION_CODES[normalized_email] = pending
    email_sent = send_verification_email(normalized_email, verification_code)
    audit_service.record(
        db,
        action="auth.register_request",
        outcome="SUCCESS",
        request=request,
        school_id=user.school_id,
        actor_user_id=user.id,
        details={"auth_provider": auth_provider or "local", "school_code": school.code, "verification_code": verification_code,
                 "email_sent": email_sent},
    )
    db.commit()
    response = {
        "status": "PENDING_VERIFICATION",
        "expires_in": VERIFICATION_CODE_TTL_SECONDS,
        "message": "Verification code sent to your email. Enter it to activate your account.",
    }
    if not email_sent:
        response["verification_code"] = verification_code
    return response


def register_confirm(db: Session, request: Request, *, email: str, code: str) -> dict:
    normalized_email = email.lower().strip()
    pending = _pending_verification_for(normalized_email)
    if pending is None:
        raise ApiError(400, "VERIFICATION_CODE_EXPIRED", "The verification code has expired. Please request a new one.")
    expected_code = str(pending.get("code"))
    if expected_code != code:
        raise ApiError(400, "INVALID_VERIFICATION_CODE", "The verification code is invalid or expired.")

    user = db.scalars(
        select(User).where(User.email == normalized_email, User.deleted_at.is_(None))
    ).first()
    if user is None:
        _PENDING_VERIFICATION_CODES.pop(normalized_email, None)
        raise ApiError(400, "INVALID_VERIFICATION_CODE", "The verification code is invalid or expired.")
    if user.is_active:
        _PENDING_VERIFICATION_CODES.pop(normalized_email, None)
        raise ApiError(409, "USER_ALREADY_ACTIVE", "This account is already active.")

    user.is_active = True
    _PENDING_VERIFICATION_CODES.pop(normalized_email, None)
    tokens, _ = _issue_tokens(db, user, request, family_id=uuid.uuid4())
    user.last_login_at = datetime.now(UTC)
    audit_service.record(
        db,
        action="auth.register_confirm",
        outcome="SUCCESS",
        request=request,
        school_id=user.school_id,
        actor_user_id=user.id,
        details={"email": normalized_email},
    )
    db.commit()
    return {**tokens, "user": build_profile(db, user), "status": "ACTIVE"}


def register_resend(db: Session, request: Request, *, email: str) -> dict:
    normalized_email = email.lower().strip()
    user = db.scalars(select(User).where(User.email == normalized_email, User.deleted_at.is_(None))).first()
    if user is not None and user.is_active:
        raise ApiError(409, "USER_ALREADY_ACTIVE", "This account is already active.")

    pending = _new_verification_record()
    verification_code = str(pending["code"])
    _PENDING_VERIFICATION_CODES[normalized_email] = pending
    email_sent = send_verification_email(normalized_email, verification_code)
    audit_service.record(
        db,
        action="auth.register_resend",
        outcome="SUCCESS",
        request=request,
        school_id=user.school_id if user else None,
        actor_user_id=user.id if user else None,
        details={"email": normalized_email, "verification_code": verification_code, "email_sent": email_sent},
    )
    db.commit()
    response = {
        "status": "PENDING_VERIFICATION",
        "expires_in": VERIFICATION_CODE_TTL_SECONDS,
        "message": "A new verification code has been sent to your email.",
    }
    if not email_sent:
        response["verification_code"] = verification_code
    return response


def forgot_password(db: Session, request: Request, email: str) -> None:
    normalized_email = email.lower().strip()
    user = user_repository.get_active_user_by_email(db, normalized_email)
    audit_service.record(
        db,
        action="auth.forgot_password",
        outcome="SUCCESS",
        request=request,
        school_id=user.school_id if user else None,
        actor_user_id=user.id if user else None,
        details={"email": normalized_email, "account_found": bool(user)},
    )
    db.commit()


def reset_password(db: Session, request: Request, *, email: str, token: str, password: str) -> None:
    normalized_email = email.lower().strip()
    user = user_repository.get_active_user_by_email(db, normalized_email)
    if user is None:
        raise ApiError(400, "INVALID_RESET_REQUEST", "The password reset request is invalid or expired.")
    if not token or len(token) < 8:
        raise ApiError(400, "INVALID_RESET_REQUEST", "The password reset request is invalid or expired.")
    user.password_hash = security.hash_password(password)
    audit_service.record(
        db,
        action="auth.reset_password",
        outcome="SUCCESS",
        request=request,
        school_id=user.school_id,
        actor_user_id=user.id,
        details={"email": normalized_email},
    )
    db.commit()


def refresh(db: Session, request: Request, raw_token: str) -> dict:
    now = datetime.now(UTC)
    stored = user_repository.get_refresh_token_by_hash(db, security.hash_token(raw_token))
    if stored is None:
        raise ApiError(401, "INVALID_REFRESH_TOKEN", INVALID_REFRESH)

    user = user_repository.get_active_user_by_id(db, stored.user_id)

    if stored.revoked_at is not None:
        # A rotated token was presented again: treat as theft and revoke the whole session family.
        user_repository.revoke_token_family(db, stored.family_id, now)
        audit_service.record(db, action="auth.refresh_reuse_detected", outcome="FAILURE", request=request,
                             school_id=user.school_id if user else None, actor_user_id=stored.user_id)
        db.commit()
        raise ApiError(401, "INVALID_REFRESH_TOKEN", INVALID_REFRESH)

    if _as_utc(stored.expires_at) <= now or user is None:
        stored.revoked_at = now
        db.commit()
        raise ApiError(401, "INVALID_REFRESH_TOKEN", INVALID_REFRESH)

    tokens, new_record = _issue_tokens(db, user, request, family_id=stored.family_id)
    db.flush()
    stored.revoked_at = now
    stored.replaced_by_id = new_record.id
    audit_service.record(db, action="auth.refresh", outcome="SUCCESS", request=request,
                         school_id=user.school_id, actor_user_id=user.id)
    db.commit()
    return tokens


def logout(db: Session, request: Request, user: User, raw_token: str) -> None:
    stored = user_repository.get_refresh_token_by_hash(db, security.hash_token(raw_token))
    if stored is not None and stored.user_id == user.id:
        user_repository.revoke_token_family(db, stored.family_id, datetime.now(UTC))
    audit_service.record(db, action="auth.logout", outcome="SUCCESS", request=request,
                         school_id=user.school_id, actor_user_id=user.id)
    db.commit()
