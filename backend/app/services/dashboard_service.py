from datetime import UTC, datetime

from sqlalchemy.orm import Session

from sqlalchemy import select

from app.models import StudentJourney, User
from app.repositories import dashboard_repository as repo
from app.repositories import user_repository

# Journey/trip/alert metrics need trips, RFID events and alerts (Weeks 2-4). Until then they are null,
# never zero, so the dashboard cannot imply "no students on board" when the data simply does not exist yet.
UNAVAILABLE_METRICS: list[str] = []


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
    journeys = db.scalars(
        select(StudentJourney).where(StudentJourney.school_id == school_id)
    ).all()
    active_statuses = {"BOARDED", "IN_TRANSIT"}
    summary.update({
        "active_buses": len({journey.bus_id for journey in journeys if journey.status in active_statuses and journey.bus_id}),
        "students_on_board": sum(1 for journey in journeys if journey.status in active_statuses),
        "students_awaiting_pickup": sum(1 for journey in journeys if journey.status in {"WAITING_FOR_PICKUP", "BOARDING_PENDING"}),
        "students_journey_completed": sum(1 for journey in journeys if journey.status in {"ARRIVED", "EXITED", "COMPLETED", "JOURNEY_COMPLETED"}),
        "delayed_buses": 0,
        "active_safety_alerts": 0,
    })
    return summary
