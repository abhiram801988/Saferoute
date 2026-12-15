"""Load clearly-synthetic demo data into the database.

Usage (from the repository root, with the virtual environment active):
    python scripts/seed_synthetic_data.py

Requires SEED_ADMIN_EMAIL and SEED_ADMIN_PASSWORD in the environment or .env.
Safe to run more than once: if the demo school already exists, nothing is changed.
All names, phone numbers, emails and registration numbers are fictional.
"""

import math
import random
import sys
import uuid
from datetime import date, timedelta
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "backend"))

from pydantic import Field, SecretStr  # noqa: E402
from pydantic_settings import BaseSettings, SettingsConfigDict  # noqa: E402
from sqlalchemy import delete, select  # noqa: E402
from sqlalchemy.orm import Session  # noqa: E402

from app.core.security import hash_password  # noqa: E402
from app.database import get_session_factory  # noqa: E402
from app.models import (  # noqa: E402
    Bus,
    BusStatus,
    Driver,
    DriverAvailability,
    Parent,
    Role,
    RoleName,
    School,
    Student,
    StudentParentMapping,
    User,
    UserRole,
)

DEMO_SCHOOL_CODE = "SR-DEMO-001"
STUDENT_COUNT = 100
BUS_COUNT = 10
DRIVER_COUNT = 12
SEED = 20261128  # deterministic output; not used for anything security-related

FIRST_NAMES = ["Aarav", "Diya", "Kabir", "Anaya", "Vihaan", "Isha", "Arjun", "Meera", "Reyansh", "Saanvi",
               "Advait", "Kiara", "Ishaan", "Myra", "Vivaan", "Aditi", "Rohan", "Tara", "Dhruv", "Nisha"]
LAST_NAMES = ["Sample", "Demo", "Testwala", "Mockam", "Placeholder", "Fictiva", "Synthkar", "Examplan"]
CLASSES = ["1", "2", "3", "4", "5", "6", "7", "8", "9", "10"]
SECTIONS = ["A", "B", "C"]


def ensure_roles(db: Session) -> dict[str, Role]:
    roles = {role.name: role for role in db.scalars(select(Role))}
    for name in RoleName:
        if name.value not in roles:
            role = Role(name=name.value, description=name.value.replace("_", " ").title())
            db.add(role)
            roles[name.value] = role
    db.flush()
    return roles


def seed(db: Session, admin_email: str, admin_password: str) -> None:
    roles = ensure_roles(db)
    school = db.scalars(select(School).where(School.code == DEMO_SCHOOL_CODE)).first()
    if school is None:
        school = School(code=DEMO_SCHOOL_CODE, name="SafeRoute Demo School (Synthetic)",
                        timezone="Asia/Kolkata", is_synthetic=True)
        db.add(school)
        db.flush()
        print(f"Created demo school {DEMO_SCHOOL_CODE}.")
    else:
        print(f"Demo school {DEMO_SCHOOL_CODE} already exists - updating demo admin credentials.")

    admin = db.scalars(select(User).where(User.email == admin_email.lower())).first()
    if admin is None:
        admin = User(school_id=school.id, email=admin_email.lower(), full_name="Demo School Administrator",
                     password_hash=hash_password(admin_password), is_active=True)
        db.add(admin)
    else:
        admin.school_id = school.id
        admin.full_name = "Demo School Administrator"
        admin.password_hash = hash_password(admin_password)
        admin.is_active = True
    db.flush()

    if RoleName.SCHOOL_ADMIN.value not in {role.name for role in admin.roles}:
        db.add(UserRole(user_id=admin.id, role_id=roles[RoleName.SCHOOL_ADMIN.value].id))

    if not db.scalars(select(Student.id).where(Student.school_id == school.id).limit(1)).first():
        rng = random.Random(SEED)  # noqa: S311 - reproducible fake data, not used for security
        for i in range(1, BUS_COUNT + 1):
            db.add(Bus(school_id=school.id, bus_code=f"B-{i:02d}", registration_number=f"SIM-BUS-{i:04d}",
                       seating_capacity=rng.choice([32, 40, 48]), status=BusStatus.IN_SERVICE.value))

        for i in range(1, DRIVER_COUNT + 1):
            availability = DriverAvailability.OFF_DUTY if i > BUS_COUNT else DriverAvailability.AVAILABLE
            db.add(Driver(school_id=school.id, employee_code=f"DRV-{i:03d}",
                          full_name=f"{rng.choice(FIRST_NAMES)} {rng.choice(LAST_NAMES)} (Synthetic Driver)",
                          phone=f"+91-00000-{i:05d}", licence_number=f"SIM-DL-{i:06d}",
                          licence_expiry_date=date.today() + timedelta(days=rng.randint(20, 900)),
                          availability_status=availability.value))

        parents: list[Parent] = []
        parent_role = roles[RoleName.PARENT.value]
        for n in range(1, 79):
            angle = (n * 137.508) * math.pi / 180
            distance_km = 3 + ((n * 2.37) % 15)
            latitude = 12.9716 + (distance_km / 111) * math.cos(angle)
            longitude = 77.5946 + (distance_km / (111 * math.cos(12.9716 * math.pi / 180))) * math.sin(angle)
            parent = Parent(id=uuid.uuid4(), school_id=school.id, full_name=f"Guardian {n:03d} (Synthetic)",
                            phone=f"+91-00001-{n:05d}", email=f"guardian{n:03d}@example.invalid",
                            address=f"Synthetic Bengaluru pickup zone {n:03d}", latitude=latitude, longitude=longitude)
            db.add(parent)
            db.flush()

            parent_user = User(school_id=school.id, email=parent.email, full_name=parent.full_name,
                               password_hash=hash_password("DemoParent@2025"), is_active=True)
            db.add(parent_user)
            db.flush()
            db.add(UserRole(user_id=parent_user.id, role_id=parent_role.id))
            parent.user_id = parent_user.id
            parents.append(parent)

        for i in range(1, STUDENT_COUNT + 1):
            student = Student(id=uuid.uuid4(), school_id=school.id, student_code=f"ST{i:03d}",
                              admission_number=f"ADM-SIM-{i:05d}", first_name=rng.choice(FIRST_NAMES),
                              last_name=rng.choice(LAST_NAMES), class_name=rng.choice(CLASSES),
                              section=rng.choice(SECTIONS))
            db.add(student)
            db.flush()
            parent_index = (i - 1) * len(parents) // STUDENT_COUNT
            db.add(StudentParentMapping(school_id=school.id, student_id=student.id,
                                        parent_id=parents[parent_index].id,
                                        relationship_type="GUARDIAN", is_primary=True))

        print(f"Created school '{school.name}' with {STUDENT_COUNT} students, {len(parents)} parents, "
              f"{BUS_COUNT} buses, {DRIVER_COUNT} drivers and admin user {admin.email}.")
    else:
        print(f"Demo data already exists for {school.code}; repairing deterministic student-parent hierarchy.")
        parent_role = roles[RoleName.PARENT.value]
        existing_parents = db.scalars(
            select(Parent).where(Parent.school_id == school.id, Parent.deleted_at.is_(None)).order_by(Parent.email)
        ).all()
        for n, parent in enumerate(existing_parents, start=1):
            angle = (n * 137.508) * math.pi / 180
            distance_km = 3 + ((n * 2.37) % 15)
            parent.latitude = 12.9716 + (distance_km / 111) * math.cos(angle)
            parent.longitude = 77.5946 + (distance_km / (111 * math.cos(12.9716 * math.pi / 180))) * math.sin(angle)
            parent.address = f"Synthetic Bengaluru pickup zone {n:03d}"
            if parent.email:
                parent_user = db.scalars(select(User).where(User.email == parent.email.lower())).first()
                if parent_user is None:
                    parent_user = User(school_id=school.id, email=parent.email.lower(), full_name=parent.full_name,
                                       password_hash=hash_password("DemoParent@2025"), is_active=True)
                    db.add(parent_user)
                    db.flush()
                if parent_role not in parent_user.roles:
                    db.add(UserRole(user_id=parent_user.id, role_id=parent_role.id))
                parent.user_id = parent_user.id

        db.execute(delete(StudentParentMapping).where(StudentParentMapping.school_id == school.id))
        existing_students = db.scalars(
            select(Student).where(Student.school_id == school.id, Student.deleted_at.is_(None)).order_by(Student.student_code)
        ).all()
        for i, student in enumerate(existing_students, start=1):
            if existing_parents:
                parent_index = (i - 1) * len(existing_parents) // len(existing_students)
                db.add(StudentParentMapping(school_id=school.id, student_id=student.id,
                                            parent_id=existing_parents[parent_index].id,
                                            relationship_type="GUARDIAN", is_primary=True))

    db.commit()
    print(f"Demo admin ready: {admin.email} ({school.code})")


class SeedSettings(BaseSettings):
    model_config = SettingsConfigDict(env_file=REPO_ROOT / ".env", env_file_encoding="utf-8", extra="ignore")

    seed_admin_email: str = Field(pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
    seed_admin_password: SecretStr = Field(min_length=12, max_length=72)


def main() -> int:
    settings = SeedSettings()  # type: ignore[call-arg]
    password = settings.seed_admin_password.get_secret_value()
    if "CHANGE_ME" in password:
        print("Set SEED_ADMIN_PASSWORD in .env to your own value first.", file=sys.stderr)
        return 1
    with get_session_factory()() as db:
        seed(db, settings.seed_admin_email, password)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
