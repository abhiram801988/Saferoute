"""Versioned real-time event envelope (contract only on Day 1; publishing starts in Week 3)."""

import enum
import uuid
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

EVENT_SCHEMA_VERSION = "1.0"


class EventType(str, enum.Enum):
    STUDENT_BOARDING_PENDING = "student.boarding_pending"
    STUDENT_BOARDED = "student.boarded"
    STUDENT_EXITED = "student.exited"
    STUDENT_HANDOVER_CONFIRMED = "student.handover_confirmed"
    STUDENT_JOURNEY_COMPLETED = "student.journey_completed"
    STUDENT_VERIFICATION_REQUIRED = "student.verification_required"
    BUS_LOCATION_UPDATED = "bus.location_updated"
    BUS_DELAYED = "bus.delayed"
    BUS_ROUTE_DEVIATION = "bus.route_deviation"
    BUS_OFFLINE = "bus.offline"
    BUS_APPROACHING_STOP = "bus.approaching_stop"
    TRIP_STARTED = "trip.started"
    TRIP_COMPLETED = "trip.completed"
    EMERGENCY_TRIGGERED = "emergency.triggered"
    ALERT_CREATED = "alert.created"
    ALERT_RESOLVED = "alert.resolved"


class EventEnvelope(BaseModel):
    model_config = ConfigDict(extra="forbid", title="SafeRouteEventEnvelope")

    schema_version: Literal["1.0"] = Field(default=EVENT_SCHEMA_VERSION)
    event_id: uuid.UUID = Field(description="Unique ID; consumers must de-duplicate on this value")
    event_type: EventType
    school_id: uuid.UUID
    timestamp: datetime = Field(description="UTC time the event occurred (ISO 8601)")
    sequence: int | None = Field(default=None, ge=0, description="Per-entity sequence for out-of-order handling")
    data: dict[str, Any]
