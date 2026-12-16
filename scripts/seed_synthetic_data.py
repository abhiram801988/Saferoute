"""Load clearly-synthetic demo data into the database.

Usage (from the repository root, with the virtual environment active):
    python scripts/seed_synthetic_data.py                    # school, people, buses + transport data
    python scripts/seed_synthetic_data.py --transport-only   # only routes, assignments and past history

Requires SEED_ADMIN_EMAIL and SEED_ADMIN_PASSWORD in the environment or .env (not needed for --transport-only).
Safe to run more than once: existing routes, assignments and trip history are never duplicated.
Transport history covers past school days only; today's attendance and trips come from real marking/RFID events.
All names, phone numbers, emails and registration numbers are fictional.
"""

import hashlib
import math
import random
import sys
import uuid
from datetime import UTC, date, datetime, time, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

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
    StudentAttendance,
    StudentParentMapping,
    StudentTransportAssignment,
    StudentTrip,
    TransportRoute,
    User,
    UserRole,
)
from app.services.sensor_processor import get_rules  # noqa: E402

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
    seed_transport(db, school)


SCHOOL_CENTRE = (12.9716, 77.5946)
HISTORY_DAYS = 14
ATTENDANT_NAMES = ["Lakshmi", "Ravi", "Fatima", "Joseph", "Priya", "Suresh", "Kavya", "Imran", "Deepa", "Manoj"]


def _local(zone: ZoneInfo, day: date, at: time, minutes: float = 0) -> datetime:
    return (datetime.combine(day, at, tzinfo=zone) + timedelta(minutes=minutes)).astimezone(UTC)


def _shift(at: time, minutes: int) -> time:
    return (datetime.combine(date(2000, 1, 1), at) + timedelta(minutes=minutes)).time()


def seed_transport(db: Session, school: School) -> None:
    """Synthetic routes, student assignments and past attendance/trip history (never today, never live GPS)."""
    if not school.is_synthetic:
        print("Skipping transport seed: school is not marked synthetic.")
        return
    rng = random.Random(SEED + 7)  # noqa: S311 - reproducible fake data, not used for security
    zone = ZoneInfo(school.timezone or "Asia/Kolkata")

    rules = get_rules(db, school.id)
    if rules.geofence_latitude is None:
        rules.geofence_latitude, rules.geofence_longitude = SCHOOL_CENTRE
        print("Configured the school/parking geofence for RFID + IR trip verification.")

    routes = db.scalars(select(TransportRoute).where(TransportRoute.school_id == school.id)
                        .order_by(TransportRoute.route_code)).all()
    if not routes:
        buses = db.scalars(select(Bus).where(Bus.school_id == school.id).order_by(Bus.bus_code)).all()
        drivers = db.scalars(select(Driver).where(Driver.school_id == school.id,
                                                  Driver.availability_status == DriverAvailability.AVAILABLE.value)
                             .order_by(Driver.employee_code)).all()
        for index, bus in enumerate(buses):
            driver = drivers[index] if index < len(drivers) else None
            db.add(TransportRoute(
                school_id=school.id, route_code=f"R-{index + 1:02d}", name=f"Synthetic Route {index + 1:02d}",
                bus_id=bus.id, driver_id=driver.id if driver else None,
                attendant_name=f"{ATTENDANT_NAMES[index % len(ATTENDANT_NAMES)]} (Synthetic Attendant)",
                attendant_phone=f"+91-00002-{index + 1:05d}",
                morning_start_time=time(7, 0), school_arrival_time=time(8, 20), evening_departure_time=time(15, 30),
            ))
        db.flush()
        routes = db.scalars(select(TransportRoute).where(TransportRoute.school_id == school.id)
                            .order_by(TransportRoute.route_code)).all()
        print(f"Created {len(routes)} synthetic transport routes.")
    if not routes:
        print("No buses available; skipping assignments and history.")
        return

    students = db.scalars(select(Student).where(Student.school_id == school.id, Student.deleted_at.is_(None))
                          .order_by(Student.student_code)).all()
    by_class: dict[tuple[str, str], list[Student]] = {}
    for student in students:
        by_class.setdefault((student.class_name, student.section), []).append(student)
        if student.date_of_birth is None and student.class_name.isdigit():
            age = 5 + int(student.class_name)
            student.date_of_birth = date(date.today().year - age, rng.randint(1, 12), rng.randint(1, 28))
        if student.gender is None:
            student.gender = rng.choice(["MALE", "FEMALE"])
    for group in by_class.values():
        for roll, student in enumerate(sorted(group, key=lambda s: (s.first_name, s.last_name)), start=1):
            if student.roll_number is None:
                student.roll_number = str(roll)

    assigned = {row.student_id for row in db.scalars(select(StudentTransportAssignment)
                                                     .where(StudentTransportAssignment.school_id == school.id))}
    pending: dict[uuid.UUID, list[tuple[float, Student, Parent | None]]] = {}
    for student in students:
        if student.id in assigned:
            continue
        parent = db.execute(
            select(Parent).join(StudentParentMapping, StudentParentMapping.parent_id == Parent.id)
            .where(StudentParentMapping.student_id == student.id, Parent.deleted_at.is_(None))
            .order_by(StudentParentMapping.is_primary.desc()).limit(1)
        ).scalars().first()
        lat, lng = (parent.latitude, parent.longitude) if parent else (None, None)
        if lat is None or lng is None:
            index = int(hashlib.sha256(student.student_code.encode()).hexdigest(), 16) % len(routes)
            distance = 0.0
        else:
            bearing = math.degrees(math.atan2(lng - SCHOOL_CENTRE[1], lat - SCHOOL_CENTRE[0])) % 360
            index = int(bearing / (360 / len(routes))) % len(routes)
            distance = math.hypot(lat - SCHOOL_CENTRE[0], lng - SCHOOL_CENTRE[1])
        pending.setdefault(routes[index].id, []).append((distance, student, parent))

    route_by_id = {route.id: route for route in routes}
    created = 0
    for route_id, riders in pending.items():
        riders.sort(key=lambda rider: rider[0], reverse=True)  # farthest is picked up first, dropped last
        for order, (_, student, parent) in enumerate(riders):
            route = route_by_id[route_id]
            db.add(StudentTransportAssignment(
                school_id=school.id, student_id=student.id, route_id=route_id,
                stop_name=f"{route.route_code} Stop {order + 1:02d}",
                pickup_location=parent.address if parent else None,
                pickup_latitude=parent.latitude if parent else None,
                pickup_longitude=parent.longitude if parent else None,
                pickup_time=_shift(time(7, 0), min(order * 4, 75)),
                drop_location=parent.address if parent else None,
                drop_latitude=parent.latitude if parent else None,
                drop_longitude=parent.longitude if parent else None,
                drop_time=_shift(time(15, 40), min((len(riders) - 1 - order) * 4, 75)),
            ))
            created += 1
    db.flush()
    if created:
        print(f"Assigned {created} students to synthetic routes.")

    if db.scalars(select(StudentTrip.id).where(StudentTrip.school_id == school.id).limit(1)).first():
        print("Trip history already exists; not regenerating it.")
        db.commit()
        return

    today = datetime.now(UTC).astimezone(zone).date()
    assignments = db.scalars(select(StudentTransportAssignment)
                             .where(StudentTransportAssignment.school_id == school.id)).all()
    school_days = [today - timedelta(days=offset) for offset in range(1, HISTORY_DAYS + 1)]
    school_days = [day for day in school_days if day.weekday() != 6]
    attendance_rows = trip_rows = 0
    for day in school_days:
        for assignment in assignments:
            student_parent = db.execute(
                select(Parent).join(StudentParentMapping, StudentParentMapping.parent_id == Parent.id)
                .where(StudentParentMapping.student_id == assignment.student_id)
                .order_by(StudentParentMapping.is_primary.desc()).limit(1)
            ).scalars().first()
            route = route_by_id.get(assignment.route_id)
            roll = rng.random()
            status = ("ABSENT" if roll < 0.03 else "ON_LEAVE" if roll < 0.05 else "LATE" if roll < 0.10 else "PRESENT")
            arrival = None
            if status == "PRESENT":
                arrival = _local(zone, day, time(8, 22), rng.uniform(0, 12))
            elif status == "LATE":
                arrival = _local(zone, day, time(9, 5), rng.uniform(0, 30))
            db.add(StudentAttendance(
                school_id=school.id, student_id=assignment.student_id, attendance_date=day, status=status,
                marked_at=_local(zone, day, time(9, 40), rng.uniform(0, 10)), arrival_time=arrival, source="SEED",
                remarks="Synthetic attendance record",
            ))
            attendance_rows += 1
            if status not in {"PRESENT", "LATE"}:
                continue

            common = {"school_id": school.id, "student_id": assignment.student_id, "trip_date": day,
                      "route_id": assignment.route_id, "bus_id": route.bus_id if route else None, "source": "SEED"}
            if status == "LATE" or rng.random() < 0.03:
                morning = StudentTrip(**common, direction="MORNING", status="MISSED",
                                      scheduled_time=assignment.pickup_time, pickup_location=assignment.pickup_location,
                                      drop_location=school.name)
            else:
                boarded = _local(zone, day, assignment.pickup_time or time(7, 30), rng.uniform(-2, 6))
                morning = StudentTrip(
                    **common, direction="MORNING", status="COMPLETED", scheduled_time=assignment.pickup_time,
                    pickup_location=assignment.pickup_location, boarded_at=boarded,
                    boarding_latitude=_jitter(rng, assignment.pickup_latitude),
                    boarding_longitude=_jitter(rng, assignment.pickup_longitude),
                    drop_location=school.name, dropped_at=_local(zone, day, time(8, 15), rng.uniform(0, 8)),
                    drop_latitude=SCHOOL_CENTRE[0], drop_longitude=SCHOOL_CENTRE[1],
                )
            db.add(morning)

            evening_roll = rng.random()
            if evening_roll < 0.04:
                evening = StudentTrip(**common, direction="EVENING", status="MISSED",
                                      scheduled_time=assignment.drop_time, pickup_location=school.name,
                                      drop_location=assignment.drop_location)
            else:
                dropped = None if evening_roll < 0.05 else _local(zone, day, assignment.drop_time or time(16, 0),
                                                                    rng.uniform(-2, 8))
                confirmed = dropped is not None and rng.random() < 0.95
                evening = StudentTrip(
                    **common, direction="EVENING", status="COMPLETED" if dropped else "BOARDED",
                    scheduled_time=assignment.drop_time, pickup_location=school.name,
                    boarded_at=_local(zone, day, time(15, 30), rng.uniform(0, 6)),
                    boarding_latitude=SCHOOL_CENTRE[0], boarding_longitude=SCHOOL_CENTRE[1],
                    drop_location=assignment.drop_location, dropped_at=dropped,
                    drop_latitude=_jitter(rng, assignment.drop_latitude) if dropped else None,
                    drop_longitude=_jitter(rng, assignment.drop_longitude) if dropped else None,
                    handover_confirmed=confirmed,
                    handover_to=(student_parent.full_name if student_parent else "Guardian") if confirmed else None,
                    handover_at=dropped + timedelta(minutes=1) if confirmed else None,
                )
            db.add(evening)
            trip_rows += 2
    db.commit()
    print(f"Created {attendance_rows} synthetic attendance records and {trip_rows} trip records "
          f"for {len(school_days)} school days before {today.isoformat()}.")


def _jitter(rng: random.Random, value: float | None) -> float | None:
    return None if value is None else value + rng.uniform(-0.0004, 0.0004)


class SeedSettings(BaseSettings):
    model_config = SettingsConfigDict(env_file=REPO_ROOT / ".env", env_file_encoding="utf-8", extra="ignore")

    seed_admin_email: str = Field(pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
    seed_admin_password: SecretStr = Field(min_length=12, max_length=72)


def main() -> int:
    from app.main import ensure_database_schema

    ensure_database_schema()
    if "--transport-only" in sys.argv:
        with get_session_factory()() as db:
            school = db.scalars(select(School).where(School.code == DEMO_SCHOOL_CODE)).first()
            if school is None:
                print(f"Demo school {DEMO_SCHOOL_CODE} not found; run without --transport-only first.", file=sys.stderr)
                return 1
            seed_transport(db, school)
        return 0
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
