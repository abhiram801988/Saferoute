import uuid

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import Bus, BusStatus, Driver, DriverAvailability, Parent, Student


def _count(db: Session, model, school_id: uuid.UUID, *conditions) -> int:  # type: ignore[no-untyped-def]
    stmt = (
        select(func.count())
        .select_from(model)
        .where(model.school_id == school_id, model.is_active.is_(True), model.deleted_at.is_(None), *conditions)
    )
    return int(db.scalar(stmt) or 0)


def count_students(db: Session, school_id: uuid.UUID) -> int:
    return _count(db, Student, school_id)


def count_parents(db: Session, school_id: uuid.UUID) -> int:
    return _count(db, Parent, school_id)


def count_buses(db: Session, school_id: uuid.UUID) -> int:
    return _count(db, Bus, school_id)


def count_buses_in_service(db: Session, school_id: uuid.UUID) -> int:
    return _count(db, Bus, school_id, Bus.status == BusStatus.IN_SERVICE.value)


def count_available_drivers(db: Session, school_id: uuid.UUID) -> int:
    return _count(db, Driver, school_id, Driver.availability_status == DriverAvailability.AVAILABLE.value)
