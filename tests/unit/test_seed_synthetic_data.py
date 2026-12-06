from sqlalchemy import select

from app.core.security import verify_password
from app.models import School, User
from scripts.seed_synthetic_data import DEMO_SCHOOL_CODE, seed
from tests.factories import make_school


def test_seed_updates_demo_admin_when_demo_school_already_exists(db):
    school = make_school(db, DEMO_SCHOOL_CODE)
    legacy_admin = User(
        school_id=school.id,
        email="admin@school-a.example",
        full_name="Legacy Admin",
        password_hash="old-hash",
        is_active=True,
    )
    db.add(legacy_admin)
    db.commit()

    seed(db, "admin@demo-school.example", "DemoSchoolAdmin@2025")

    admin = db.scalars(select(User).where(User.email == "admin@demo-school.example")).first()
    assert admin is not None
    assert admin.school_id == school.id
    assert admin.is_active is True
    assert verify_password("DemoSchoolAdmin@2025", admin.password_hash)
