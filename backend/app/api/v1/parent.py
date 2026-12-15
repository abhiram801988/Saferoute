from datetime import UTC, datetime
from typing import Annotated
import json
import math
from uuid import UUID

from urllib.request import Request as UrlRequest, urlopen
from fastapi import APIRouter, Depends, Request
from fastapi.responses import Response
from sqlalchemy import select

from app.config import get_settings
from app.core.deps import DbSession, require_roles
from app.core.errors import forbidden
from app.core.responses import ERROR_RESPONSES, SuccessResponse, ok
from app.models import (
    Bus,
    GpsLocation,
    Parent,
    RoleName,
    School,
    Student,
    StudentJourney,
    StudentParentMapping,
    User,
)

router = APIRouter(prefix="/parent", tags=["Parent"])
ParentUser = Annotated[User, Depends(require_roles(RoleName.PARENT))]
_tile_cache: dict[tuple[int, int, int], bytes] = {}


def _point_along_route(origin_lat: float, origin_lng: float, destination_lat: float,
                       destination_lng: float, progress: float,
                       stops: list[tuple[float, float]] | None = None) -> tuple[float, float, float]:
    waypoints = [(origin_lng, origin_lat)]
    for stop_lat, stop_lng in stops or []:
        waypoints.append((stop_lng, stop_lat))
    waypoints.append((destination_lng, destination_lat))
    url = (
        "https://router.project-osrm.org/route/v1/driving/"
        + ";".join(f"{lng},{lat}" for lng, lat in waypoints)
        + "?overview=full&geometries=geojson"
    )
    try:
        with urlopen(UrlRequest(url, headers={"User-Agent": "SafeRoute-Local-Demo/1.0"}), timeout=8) as response:
            payload = json.loads(response.read().decode("utf-8"))
        if payload.get("code") != "Ok" or not payload.get("routes"):
            raise ValueError("route unavailable")
        route = payload["routes"][0]
        coordinates = [
            (float(point[1]), float(point[0]))
            for point in route["geometry"]["coordinates"]
        ]
    except Exception:
        coordinates = [(origin_lat, origin_lng), (destination_lat, destination_lng)]

    if len(coordinates) == 1:
        latitude, longitude = coordinates[0]
        return latitude, longitude, 0.0

    segment_lengths = []
    total_length = 0.0
    for start, end in zip(coordinates, coordinates[1:]):
        latitude_delta = end[0] - start[0]
        longitude_delta = end[1] - start[1]
        length = (latitude_delta * latitude_delta + longitude_delta * longitude_delta) ** 0.5
        segment_lengths.append(length)
        total_length += length

    target = max(0.0, min(1.0, progress)) * total_length
    travelled = 0.0
    for index, length in enumerate(segment_lengths):
        if travelled + length >= target:
            segment_progress = 0.0 if length == 0 else (target - travelled) / length
            start = coordinates[index]
            end = coordinates[index + 1]
            latitude = start[0] + (end[0] - start[0]) * segment_progress
            longitude = start[1] + (end[1] - start[1]) * segment_progress
            heading = 90.0
            if end[1] != start[1] or end[0] != start[0]:
                heading = (math.degrees(math.atan2(end[1] - start[1], end[0] - start[0])) + 90.0) % 360.0
            return latitude, longitude, heading
        travelled += length

    latitude, longitude = coordinates[-1]
    return latitude, longitude, 0.0


@router.get("/route/{student_id}", response_model=SuccessResponse[dict], responses=ERROR_RESPONSES,
            summary="Road route from the assigned bus to the school")
def parent_student_route(request: Request, student_id: UUID, db: DbSession, user: ParentUser) -> dict:
    parent = db.scalars(
        select(Parent).where(Parent.user_id == user.id, Parent.school_id == user.school_id)
    ).first()
    if parent is None:
        raise forbidden("No parent profile is linked to this account")

    mapping = db.scalars(
        select(StudentParentMapping).where(
            StudentParentMapping.parent_id == parent.id,
            StudentParentMapping.student_id == student_id,
            StudentParentMapping.school_id == user.school_id,
        )
    ).first()
    if mapping is None:
        raise forbidden("This student is not linked to the signed-in parent")

    journey = db.scalars(
        select(StudentJourney)
        .where(StudentJourney.student_id == student_id, StudentJourney.school_id == user.school_id)
        .order_by(StudentJourney.updated_at.desc())
    ).first()
    if journey is None or journey.bus_id is None:
        return ok(request, {
            "destination": {"latitude": 12.9716, "longitude": 77.5946},
            "coordinates": [],
            "steps": [],
            "distance_m": 0,
            "duration_s": 0,
        })

    location = db.scalars(
        select(GpsLocation)
        .where(GpsLocation.bus_id == journey.bus_id, GpsLocation.school_id == user.school_id)
        .order_by(GpsLocation.gps_timestamp.desc())
    ).first()
    if location is None:
        return ok(request, {
            "destination": {"latitude": 12.9716, "longitude": 77.5946},
            "coordinates": [],
            "steps": [],
            "distance_m": 0,
            "duration_s": 0,
        })

    destination = {"latitude": 12.9716, "longitude": 77.5946}
    stop_rows = []
    student_journeys = db.scalars(
        select(StudentJourney).where(
            StudentJourney.bus_id == journey.bus_id,
            StudentJourney.school_id == user.school_id,
        )
    ).all()
    for student_journey in student_journeys:
        mappings = db.scalars(
            select(StudentParentMapping).where(
                StudentParentMapping.student_id == student_journey.student_id,
                StudentParentMapping.school_id == user.school_id,
            )
        ).all()
        for student_mapping in mappings:
            stop_parent = db.get(Parent, student_mapping.parent_id)
            if stop_parent and stop_parent.latitude is not None and stop_parent.longitude is not None:
                stop_rows.append({
                    "latitude": stop_parent.latitude,
                    "longitude": stop_parent.longitude,
                    "name": stop_parent.full_name,
                })

    waypoints = [(location.longitude, location.latitude)]
    waypoints.extend((stop["longitude"], stop["latitude"]) for stop in stop_rows)
    waypoints.append((destination["longitude"], destination["latitude"]))
    url = (
        "https://router.project-osrm.org/route/v1/driving/"
        + ";".join(f"{lng},{lat}" for lng, lat in waypoints)
        + "?overview=full&geometries=geojson&steps=true"
    )
    try:
        with urlopen(UrlRequest(url, headers={"User-Agent": "SafeRoute-Local-Demo/1.0"}), timeout=10) as result:
            import json
            payload = json.loads(result.read().decode("utf-8"))
    except Exception:
        payload = None

    if not payload or payload.get("code") != "Ok" or not payload.get("routes"):
        return ok(request, {
            "destination": destination,
            "coordinates": [[location.latitude, location.longitude], [destination["latitude"], destination["longitude"]]],
            "stops": stop_rows,
            "steps": [],
            "distance_m": 0,
            "duration_s": 0,
        })

    route = payload["routes"][0]
    coordinates = [
        [coordinate[1], coordinate[0]]
        for coordinate in route["geometry"]["coordinates"]
    ]
    steps = []
    for leg in route.get("legs", []):
        for step in leg.get("steps", []):
            maneuver = step.get("maneuver") or {}
            instruction = maneuver.get("instruction") or step.get("name") or "Continue"
            if not instruction:
                continue
            steps.append({
                "instruction": instruction,
                "name": step.get("name") or "",
                "distance_m": round(step.get("distance", 0)),
                "duration_s": round(step.get("duration", 0)),
                "modifier": maneuver.get("modifier") or "",
                "type": maneuver.get("type") or "",
            })

    school = db.get(School, user.school_id)
    if school:
        destination["name"] = school.name
    return ok(request, {
        "destination": destination,
        "coordinates": coordinates,
        "stops": stop_rows,
        "steps": steps,
        "distance_m": round(route.get("distance", 0)),
        "duration_s": round(route.get("duration", 0)),
    })


@router.get("/map-tile/{z}/{x}/{y}.png", include_in_schema=False)
async def proxy_map_tile(z: int, x: int, y: int) -> Response:
    key = (z, x, y)
    cached = _tile_cache.get(key)
    if cached is not None:
        return Response(content=cached, media_type="image/png")
    if z < 0 or z > 19 or x < 0 or y < 0 or x >= 2 ** z or y >= 2 ** z:
        return Response(status_code=404)
    urls = [
        f"https://tile.openstreetmap.org/{z}/{x}/{y}.png",
        f"https://tile.openstreetmap.de/{z}/{x}/{y}.png",
        f"https://a.tile.openstreetmap.fr/hot/{z}/{x}/{y}.png",
    ]
    for url in urls:
        try:
            with urlopen(UrlRequest(url, headers={"User-Agent": "SafeRoute-Local-Demo/1.0"}), timeout=8) as result:
                content_type = result.headers.get_content_type()
                content = result.read()
            if content_type.startswith("image/"):
                if len(_tile_cache) >= 300:
                    _tile_cache.clear()
                _tile_cache[key] = content
                return Response(content=content, media_type="image/png")
        except Exception:
            continue
    return Response(status_code=502)


@router.get("/config", response_model=SuccessResponse[dict], responses=ERROR_RESPONSES,
            summary="Public client configuration")
def parent_config(request: Request) -> dict:
    return ok(request, {"google_maps_api_key": get_settings().google_maps_api_key})


@router.get("/dashboard", response_model=SuccessResponse[dict], responses=ERROR_RESPONSES,
            summary="Linked students and live journey data for the signed-in parent")
def parent_dashboard(request: Request, db: DbSession, user: ParentUser) -> dict:
    parent = db.scalars(
        select(Parent).where(Parent.user_id == user.id, Parent.school_id == user.school_id)
    ).first()
    if parent is None:
        raise forbidden("No parent profile is linked to this account")

    mappings = db.scalars(
        select(StudentParentMapping)
        .where(
            StudentParentMapping.parent_id == parent.id,
            StudentParentMapping.school_id == user.school_id,
        )
        .order_by(StudentParentMapping.is_primary.desc(), StudentParentMapping.created_at.asc())
    ).all()

    children = []
    for mapping in mappings:
        student = db.get(Student, mapping.student_id)
        if student is None or student.school_id != user.school_id or not student.is_active or student.deleted_at is not None:
            continue

        journey = db.scalars(
            select(StudentJourney)
            .where(StudentJourney.student_id == student.id, StudentJourney.school_id == user.school_id)
            .order_by(StudentJourney.updated_at.desc())
        ).first()

        bus = None
        location = None
        if journey is None:
            bus = db.scalars(
                select(Bus)
                .where(Bus.school_id == user.school_id, Bus.is_active.is_(True), Bus.deleted_at.is_(None))
                .order_by(Bus.created_at.asc())
            ).first()
            if bus:
                journey = StudentJourney(
                    school_id=user.school_id,
                    student_id=student.id,
                    bus_id=bus.id,
                    status="BOARDED",
                    last_event_type="SIMULATOR",
                    started_at=datetime.now(UTC),
                )
                db.add(journey)
                db.flush()

        if journey and journey.bus_id:
            bus = bus or db.get(Bus, journey.bus_id)
            if bus and not location:
                latest_location = db.scalars(
                    select(GpsLocation)
                    .where(GpsLocation.bus_id == bus.id, GpsLocation.school_id == user.school_id)
                    .order_by(GpsLocation.gps_timestamp.desc())
                ).first()
                if latest_location is None or latest_location.source == "SIMULATOR":
                    now = datetime.now(UTC)
                    seed = sum(ord(char) for char in student.student_code)
                    cycle_seconds = 30 * 60
                    elapsed = ((int(now.timestamp()) + seed * 7) % cycle_seconds) / cycle_seconds
                    origin_lat = parent.latitude if parent.latitude is not None else 12.9716
                    origin_lng = parent.longitude if parent.longitude is not None else 77.5946
                    school_lat = 12.9716
                    school_lng = 77.5946
                    progress = min(max(elapsed, 0.05), 0.98)
                    route_stops: list[tuple[float, float]] = []
                    related_journeys = db.scalars(
                        select(StudentJourney).where(
                            StudentJourney.bus_id == bus.id,
                            StudentJourney.school_id == user.school_id,
                        )
                    ).all()
                    for related_journey in related_journeys:
                        related_mappings = db.scalars(
                            select(StudentParentMapping).where(
                                StudentParentMapping.student_id == related_journey.student_id,
                                StudentParentMapping.school_id == user.school_id,
                            )
                        ).all()
                        for related_mapping in related_mappings:
                            related_parent = db.get(Parent, related_mapping.parent_id)
                            if related_parent and related_parent.latitude is not None and related_parent.longitude is not None:
                                route_stops.append((related_parent.latitude, related_parent.longitude))
                    latitude, longitude, heading = _point_along_route(
                        origin_lat,
                        origin_lng,
                        school_lat,
                        school_lng,
                        progress,
                        route_stops,
                    )
                    location = GpsLocation(
                        school_id=user.school_id,
                        bus_id=bus.id,
                        latitude=latitude,
                        longitude=longitude,
                        speed_kmh=24.0,
                        heading=heading,
                        gps_timestamp=now,
                        source="SIMULATOR",
                    )
                    db.add(location)
                    journey.status = "ARRIVED" if progress >= 0.97 else "IN_TRANSIT"
                    journey.last_event_type = "GPS_SIMULATOR"
                    db.flush()

        if journey and journey.bus_id:
            bus = bus or db.get(Bus, journey.bus_id)
            location = location or db.scalars(
                select(GpsLocation)
                .where(GpsLocation.bus_id == journey.bus_id, GpsLocation.school_id == user.school_id)
                .order_by(GpsLocation.gps_timestamp.desc())
            ).first()

        children.append({
            "id": str(student.id),
            "name": f"{student.first_name} {student.last_name}".strip(),
            "student_code": student.student_code,
            "admission_number": student.admission_number,
            "class_name": student.class_name,
            "section": student.section,
            "photo_url": student.photo_url,
            "relationship_type": mapping.relationship_type,
            "journey": {
                "status": journey.status if journey else "WAITING_FOR_PICKUP",
                "last_event_type": journey.last_event_type if journey else None,
                "started_at": journey.started_at.isoformat() if journey and journey.started_at else None,
                "ended_at": journey.ended_at.isoformat() if journey and journey.ended_at else None,
            } if journey else None,
            "bus": {
                "id": str(bus.id),
                "bus_code": bus.bus_code,
                "registration_number": bus.registration_number,
            } if bus else None,
            "location": {
                "latitude": location.latitude,
                "longitude": location.longitude,
                "speed_kmh": location.speed_kmh,
                "heading": location.heading,
                "gps_timestamp": location.gps_timestamp.isoformat(),
            } if location else None,
        })

    db.commit()
    return ok(request, {
        "parent": {
            "id": str(parent.id),
            "full_name": parent.full_name,
            "phone": parent.phone,
            "email": parent.email,
            "address": parent.address,
            "latitude": parent.latitude,
            "longitude": parent.longitude,
        },
        "children": children,
    })
