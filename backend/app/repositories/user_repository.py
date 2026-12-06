import uuid
from datetime import datetime

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.models import RefreshToken, School, User


def get_active_user_by_email(db: Session, email: str) -> User | None:
    stmt = select(User).where(User.email == email.lower(), User.is_active.is_(True), User.deleted_at.is_(None))
    return db.scalars(stmt).first()


def get_school_by_code(db: Session, code: str) -> School | None:
    stmt = select(School).where(School.code == code.upper(), School.is_active.is_(True), School.deleted_at.is_(None))
    return db.scalars(stmt).first()


def get_active_user_by_id(db: Session, user_id: uuid.UUID) -> User | None:
    stmt = select(User).where(User.id == user_id, User.is_active.is_(True), User.deleted_at.is_(None))
    return db.scalars(stmt).first()


def get_school(db: Session, school_id: uuid.UUID) -> School | None:
    return db.get(School, school_id)


def get_refresh_token_by_hash(db: Session, token_hash: str) -> RefreshToken | None:
    return db.scalars(select(RefreshToken).where(RefreshToken.token_hash == token_hash)).first()


def revoke_token_family(db: Session, family_id: uuid.UUID, when: datetime) -> None:
    db.execute(
        update(RefreshToken)
        .where(RefreshToken.family_id == family_id, RefreshToken.revoked_at.is_(None))
        .values(revoked_at=when)
    )
