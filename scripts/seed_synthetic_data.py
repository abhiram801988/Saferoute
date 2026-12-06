"""Load clearly-synthetic demo data into the database.

Usage (from the repository root, with the virtual environment active):
    python scripts/seed_synthetic_data.py

Requires SEED_ADMIN_EMAIL and SEED_ADMIN_PASSWORD in the environment or .env.
Safe to run more than once: if the demo school already exists, nothing is changed.
All names, phone numbers, emails and registration numbers are fictional.
"""

import random
import sys
import uuid
from datetime import date, timedelta
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "backend"))

from pydantic import Field, SecretStr  # noqa: E402
from pydantic_settings import BaseSettings, SettingsConfigDict  # noqa: E402
from sqlalchemy import select  # noqa: E402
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
        for i in range(1, STUDENT_COUNT + 1):
            student = Student(id=uuid.uuid4(), school_id=school.id, student_code=f"ST{i:03d}",
                              admission_number=f"ADM-SIM-{i:05d}", first_name=rng.choice(FIRST_NAMES),
                              last_name=rng.choice(LAST_NAMES), class_name=rng.choice(CLASSES),
                              section=rng.choice(SECTIONS))
            db.add(student)
            if not parents or rng.random() >= 0.25:
                n = len(parents) + 1
                parents.append(Parent(id=uuid.uuid4(), school_id=school.id, full_name=f"Guardian {n:03d} (Synthetic)",
                                      phone=f"+91-00001-{n:05d}", email=f"guardian{n:03d}@example.invalid"))
                db.add(parents[-1])
            db.add(StudentParentMapping(school_id=school.id, student_id=student.id, parent_id=parents[-1].id,
                                        relationship_type="GUARDIAN", is_primary=True))

        print(f"Created school '{school.name}' with {STUDENT_COUNT} students, {len(parents)} parents, "
              f"{BUS_COUNT} buses, {DRIVER_COUNT} drivers and admin user {admin.email}.")
    else:
        print(f"Demo data already exists for {school.code}; keeping the existing synthetic records.")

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
