from datetime import UTC, datetime

from sqlalchemy.orm import Session

from app.models import User
from app.repositories import dashboard_repository as repo
from app.repositories import user_repository

# Journey/trip/alert metrics need trips, RFID events and alerts (Weeks 2-4). Until then they are null,
# never zero, so the dashboard cannot imply "no students on board" when the data simply does not exist yet.
UNAVAILABLE_METRICS = [
    "active_buses",
    "students_on_board",
    "students_awaiting_pickup",
    "students_journey_completed",
    "delayed_buses",
    "active_safety_alerts",
]


def get_summary(db: Session, user: User) -> dict:
    school_id = user.school_id
    school = user_repository.get_school(db, school_id)
    summary: dict = {
        "total_students": repo.count_students(db, school_id),
        "total_parents": repo.count_parents(db, school_id),
        "total_buses": repo.count_buses(db, school_id),
        "buses_in_service": repo.count_buses_in_service(db, school_id),
        "available_drivers": repo.count_available_drivers(db, school_id),
        "unavailable_metrics": UNAVAILABLE_METRICS,
        "is_synthetic_data": bool(school and school.is_synthetic),
        "generated_at": datetime.now(UTC),
    }
    summary.update({metric: None for metric in UNAVAILABLE_METRICS})
    return summary
