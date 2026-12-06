import uuid
from datetime import UTC, datetime
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select

from app.core.deps import CurrentUser, DbSession
from app.core.errors import ApiError
from app.core.responses import ERROR_RESPONSES, SuccessResponse, ok
from app.models import Bus, GpsLocation, RfidTag, Student, StudentJourney, User

router = APIRouter(prefix="/devices", tags=["Devices"])
AdminUser = Annotated[User, Depends(CurrentUser)]


class GpsEventRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    bus_id: str
    latitude: float = Field(ge=-90, le=90)
    longitude: float = Field(ge=-180, le=180)
    speed_kmh: float | None = Field(default=None, ge=0)
    heading: float | None = Field(default=None, ge=0, le=360)
    gps_timestamp: datetime | None = None


class RfidEventRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    bus_id: str
    tag_code: str = Field(min_length=3, max_length=128)
    event_type: Literal["BOARDING", "EXIT"]
    reader_id: str = Field(min_length=2, max_length=64)
    door_open: bool | None = None


@router.post("/events/gps", response_model=SuccessResponse[dict], responses=ERROR_RESPONSES,
             summary="Record the latest GPS position for a bus")
def record_bus_gps(request: Request, body: GpsEventRequest, db: DbSession, user: CurrentUser) -> dict:
    bus_id = uuid.UUID(str(body.bus_id))
    bus = db.get(Bus, bus_id)
    if bus is None:
        raise ApiError(404, "BUS_NOT_FOUND", "Bus not found")
    if bus.school_id != user.school_id:
        raise ApiError(403, "BUS_FORBIDDEN", "Bus does not belong to this school")

    location = GpsLocation(
        school_id=bus.school_id,
        bus_id=bus.id,
        latitude=body.latitude,
        longitude=body.longitude,
        speed_kmh=body.speed_kmh,
        heading=body.heading,
        gps_timestamp=(body.gps_timestamp or datetime.now(UTC)),
        source="DEVICE",
    )
    db.add(location)
    db.commit()
    db.refresh(location)

    return ok(request, {
        "bus_id": str(bus.id),
        "status": "location_updated",
        "location": {"latitude": location.latitude, "longitude": location.longitude},
        "speed_kmh": location.speed_kmh,
        "heading": location.heading,
        "gps_timestamp": location.gps_timestamp.isoformat(),
    }, "GPS location recorded")


@router.post("/events/rfid", response_model=SuccessResponse[dict], responses=ERROR_RESPONSES,
             summary="Validate an RFID boarding or exit event and update student journey status")
def process_rfid_event(request: Request, body: RfidEventRequest, db: DbSession, user: CurrentUser) -> dict:
    bus_id = uuid.UUID(str(body.bus_id))
    bus = db.get(Bus, bus_id)
    if bus is None:
        raise ApiError(404, "BUS_NOT_FOUND", "Bus not found")
    if bus.school_id != user.school_id:
        raise ApiError(403, "BUS_FORBIDDEN", "Bus does not belong to this school")

    tag = db.scalars(select(RfidTag).where(RfidTag.tag_code == body.tag_code, RfidTag.school_id == user.school_id)).first()
    if tag is None:
        raise ApiError(404, "RFID_TAG_NOT_FOUND", "RFID tag not registered")

    student = db.get(Student, tag.student_id)
    if student is None or student.school_id != user.school_id:
        raise ApiError(404, "STUDENT_NOT_FOUND", "Student not found for this school")

    journey = db.scalars(
        select(StudentJourney).where(StudentJourney.student_id == student.id, StudentJourney.school_id == user.school_id)
        .order_by(StudentJourney.created_at.desc())
    ).first()
    if journey is None:
        journey = StudentJourney(student_id=student.id, school_id=user.school_id, bus_id=bus.id, status="WAITING_FOR_PICKUP")
        db.add(journey)
        db.flush()

    if body.event_type == "BOARDING":
        if body.door_open is not True:
            raise ApiError(400, "BOARDING_REQUIRES_DOOR_OPEN", "Boarding requires the bus door to be open")
        journey.bus_id = bus.id
        journey.status = "BOARDED"
        journey.last_event_type = "BOARDING"
        journey.started_at = journey.started_at or datetime.now(UTC)
        message = "Student boarded the bus"
    else:
        journey.bus_id = bus.id
        journey.status = "EXITED"
        journey.last_event_type = "EXIT"
        journey.ended_at = datetime.now(UTC)
        message = "Student exited the bus"

    tag.last_seen_at = datetime.now(UTC)
    db.commit()
    db.refresh(journey)
    return ok(request, {
        "student_id": str(student.id),
        "bus_id": str(bus.id),
        "tag_code": tag.tag_code,
        "journey_status": journey.status,
        "reader_id": body.reader_id,
        "event_type": body.event_type,
        "message": message,
    }, message)
