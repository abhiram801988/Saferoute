from datetime import datetime

from pydantic import BaseModel, Field


class DashboardSummary(BaseModel):
    total_students: int
    total_parents: int
    total_buses: int
    buses_in_service: int
    available_drivers: int
    active_buses: int | None = Field(description="Buses on an active trip. null until trip management exists")
    students_on_board: int | None = None
    students_awaiting_pickup: int | None = None
    students_journey_completed: int | None = None
    delayed_buses: int | None = None
    active_safety_alerts: int | None = None
    unavailable_metrics: list[str] = Field(description="Metrics not yet backed by data (shown as '—' in the UI)")
    is_synthetic_data: bool
    generated_at: datetime
