"""FastAPI dependencies for authentication and role-based authorization."""

import uuid
from collections.abc import Callable
from typing import Annotated

import jwt
from fastapi import Depends
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from app.core.errors import forbidden, unauthorized
from app.core.security import decode_access_token
from app.database import get_db
from app.models import RoleName, User
from app.repositories import user_repository

bearer_scheme = HTTPBearer(auto_error=False, description="JWT access token from /api/v1/auth/login")

DbSession = Annotated[Session, Depends(get_db)]


def get_current_user(
    db: DbSession,
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer_scheme)],
) -> User:
    if credentials is None or credentials.scheme.lower() != "bearer":
        raise unauthorized()
    try:
        payload = decode_access_token(credentials.credentials)
        user_id = uuid.UUID(payload["sub"])
        token_school_id = uuid.UUID(payload["school_id"])
    except (jwt.PyJWTError, ValueError, KeyError):
        raise unauthorized("Access token is invalid or expired") from None

    user = user_repository.get_active_user_by_id(db, user_id)
    if user is None or user.school_id != token_school_id:
        raise unauthorized("Access token is invalid or expired")
    return user


CurrentUser = Annotated[User, Depends(get_current_user)]


def require_roles(*allowed: RoleName) -> Callable[[User], User]:
    allowed_names = {role.value for role in allowed}

    def _checker(user: CurrentUser) -> User:
        if not allowed_names.intersection(user.role_names):
            raise forbidden()
        return user

    return _checker
