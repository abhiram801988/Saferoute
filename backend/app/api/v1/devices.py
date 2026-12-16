import uuid
from datetime import UTC, datetime
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select

from app.core.deps import CurrentUser, DbSession
from app.core.errors import ApiError
from app.core.responses import ERROR_RESPONSES, SuccessResponse, ok
from app.models import Bus, GpsLocation, RfidTag, School, Student, StudentJourney, User
from app.services import transport_service as ts
from app.services.sensor_processor import IncomingEvent, SensorProcessor, latest_presence_today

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

    moment = body.gps_timestamp or datetime.now(UTC)
    location = GpsLocation(
        school_id=bus.school_id,
        bus_id=bus.id,
        latitude=body.latitude,
        longitude=body.longitude,
        speed_kmh=body.speed_kmh,
        heading=body.heading,
        gps_timestamp=moment,
        source="DEVICE",
    )
    db.add(location)
    # Feed the trip-verification pipeline so departure can be verified from this GPS stream.
    SensorProcessor(db, bus.school_id).ingest(bus, [IncomingEvent(
        event_uid=uuid.uuid4().hex, event_type="GPS", timestamp=moment, latitude=body.latitude,
        longitude=body.longitude, speed_kmh=body.speed_kmh)], source="MANUAL_API", write_gps=False)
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

    if body.event_type == "BOARDING" and body.door_open is not True:
        raise ApiError(400, "BOARDING_REQUIRES_DOOR_OPEN", "Boarding requires the bus door to be open")

    # A manual reader tap is treated as an RFID identification plus a door crossing. It goes through the same
    # verification as automatic sensors: boarding stays pending until the bus departure is verified.
    now = datetime.now(UTC)
    crossing = uuid.uuid4().hex
    direction = "ENTRY" if body.event_type == "BOARDING" else "EXIT"
    SensorProcessor(db, user.school_id).ingest(bus, [
        IncomingEvent(event_uid=f"{crossing}-rfid", event_type="RFID", timestamp=now, tag_id=tag.tag_code),
        IncomingEvent(event_uid=f"{crossing}-ir", event_type="IR", timestamp=now, direction=direction),
    ], source="MANUAL_TAP")
    db.commit()
    journey = db.scalars(select(StudentJourney).where(StudentJourney.student_id == student.id,
                                                      StudentJourney.school_id == user.school_id)).first()
    presence, _ = latest_presence_today(db, student.id, ts.school_today(db.get(School, user.school_id)))
    message = {
        "BOARDING_PENDING": "Entry detected - boarding pending trip verification",
        "BOARDING_CANCELLED": "Exit before departure - boarding cancelled",
        "DROP_CONFIRMED": "Student drop confirmed",
        "AWAITING_DROP_VERIFICATION": "Exit recorded - drop needs verification",
    }.get(presence.state if presence else "", "Sensor event recorded")
    return ok(request, {
        "student_id": str(student.id),
        "bus_id": str(bus.id),
        "tag_code": tag.tag_code,
        "journey_status": journey.status if journey else "WAITING_FOR_PICKUP",
        "presence_state": presence.state if presence else None,
        "reader_id": body.reader_id,
        "event_type": body.event_type,
        "message": message,
    }, message)
