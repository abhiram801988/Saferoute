"""Synthetic test-data builders. Never use real people's data in tests."""

from datetime import UTC, date, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.security import hash_password
from app.models import Bus, Driver, Parent, Role, School, Student, User, UserRole

TEST_PASSWORD = "FAKE-test-password-123"
_PASSWORD_HASH = hash_password(TEST_PASSWORD)


def make_school(db: Session, code: str) -> School:
    school = School(code=code, name=f"Synthetic School {code}", is_synthetic=True)
    db.add(school)
    db.commit()
    return school


def _role(db: Session, name: str) -> Role:
    role = db.scalars(select(Role).where(Role.name == name)).first()
    if role is None:
        role = Role(name=name)
        db.add(role)
        db.flush()
    return role


def make_user(db: Session, school: School, email: str, roles: list[str], *, active: bool = True) -> User:
    user = User(school_id=school.id, email=email.lower(), full_name="Synthetic User",
                password_hash=_PASSWORD_HASH, is_active=active)
    db.add(user)
    db.flush()
    for name in roles:
        db.add(UserRole(user_id=user.id, role_id=_role(db, name).id))
    db.commit()
    return user


def make_students(db: Session, school: School, count: int, *, prefix: str = "ST") -> list[Student]:
    students = [
        Student(school_id=school.id, student_code=f"{prefix}{i:03d}", admission_number=f"{prefix}-ADM-{i:04d}",
                first_name="Synthetic", last_name=f"Student{i}", class_name="5", section="A")
        for i in range(1, count + 1)
    ]
    db.add_all(students)
    db.commit()
    return students


def make_fleet(db: Session, school: School, buses: int, drivers: int, *, prefix: str) -> None:
    for i in range(1, buses + 1):
        db.add(Bus(school_id=school.id, bus_code=f"B-{i:02d}", registration_number=f"SIM-{prefix}-{i:04d}",
                   seating_capacity=40))
    for i in range(1, drivers + 1):
        db.add(Driver(school_id=school.id, employee_code=f"DRV-{i:03d}", full_name="Synthetic Driver",
                      licence_number=f"SIM-{prefix}-DL-{i:04d}", licence_expiry_date=date.today() + timedelta(days=365)))
    db.add(Parent(school_id=school.id, full_name="Synthetic Guardian"))
    db.commit()


def soft_delete(db: Session, entity: Student | Bus | Driver | Parent) -> None:
    entity.is_active = False
    entity.deleted_at = datetime.now(UTC)
    db.commit()
