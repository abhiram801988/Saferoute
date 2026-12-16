"""Sensor event processing: RFID + IR correlation, parked-bus filtering, trip verification and drop verification.

Pipeline for every incoming device event (all comparisons use the *sensor* timestamp so offline batches replay
correctly):

  ingest → timestamp validation → idempotency (source_key, event_uid) → raw SensorEvent stored (never deleted)
        → telemetry (GPS / speed / ignition) updates the bus trip session and its movement segment
        → RFID read ↔ IR crossing correlation within ``correlation_window_seconds`` (one-to-one, nearest first)
        → a correlated crossing drives the per-student presence state machine:

            ENTRY  → BOARDING_PENDING (never "boarded" yet)
            EXIT before departure verified           → BOARDING_CANCELLED   (parked-bus activity, no trip)
            departure verified while still on board  → BOARDED              (StudentTrip written, CONFIRMED)
            EXIT on a verified trip, bus stationary  → DROP_CONFIRMED / AWAITING_DROP_VERIFICATION (location check)
            EXIT while the bus is moving             → AWAITING_DROP_VERIFICATION + exception

Departure is verified only when the bus has ignition (or no ignition wire), sustained speed ≥ threshold for the
minimum duration, has moved the minimum distance, and is outside the school/parking geofence. Ignition alone or
movement inside the parking geofence never confirms a boarding.
"""

import uuid
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import (
    Bus,
    BusDevice,
    BusTripSession,
    GpsLocation,
    PresenceState,
    RfidTag,
    School,
    SensorEvent,
    SessionState,
    Student,
    StudentBusPresence,
    StudentJourney,
    StudentTransportAssignment,
    StudentTrip,
    TransportException,
    TransportRoute,
    TransportRules,
    TripDirection,
    TripStatus,
)
from app.services import transport_service as ts

LATE_SYNC_AFTER = timedelta(minutes=2)
ACTIVE_PRESENCE = {PresenceState.BOARDING_PENDING.value, PresenceState.BOARDED.value}

EXCEPTION_TITLES = {
    "UNEXPECTED_BUS": "Unexpected bus boarding",
    "UNKNOWN_RFID": "Unknown RFID tag",
    "RFID_WITHOUT_IR": "RFID without IR confirmation",
    "IR_WITHOUT_RFID": "IR crossing without RFID identification",
    "DUPLICATE_RFID": "Duplicate RFID detection",
    "CANCELLED_PARKED_ENTRY": "Cancelled parked-bus entry",
    "BOARDING_NOT_VERIFIED": "Student boarding not verified",
    "DROP_NOT_VERIFIED": "Student drop not verified",
    "DROP_WHILE_MOVING": "Exit detected while bus moving",
    "UNEXPECTED_DROP_LOCATION": "Drop at unexpected location",
    "GPS_OFFLINE": "GPS offline",
    "SENSOR_OFFLINE": "Sensor device offline",
    "SENSOR_ERROR": "Sensor error reported",
    "INCOMPLETE_TRIP": "Incomplete trip",
    "TIMESTAMP_REJECTED": "Event timestamp rejected",
}
EXCEPTION_SEVERITY = {
    "UNEXPECTED_BUS": "HIGH", "UNKNOWN_RFID": "MEDIUM", "RFID_WITHOUT_IR": "MEDIUM", "IR_WITHOUT_RFID": "MEDIUM",
    "DUPLICATE_RFID": "LOW", "CANCELLED_PARKED_ENTRY": "LOW", "BOARDING_NOT_VERIFIED": "HIGH",
    "DROP_NOT_VERIFIED": "HIGH", "DROP_WHILE_MOVING": "HIGH", "UNEXPECTED_DROP_LOCATION": "HIGH",
    "GPS_OFFLINE": "MEDIUM", "SENSOR_OFFLINE": "HIGH", "SENSOR_ERROR": "MEDIUM", "INCOMPLETE_TRIP": "MEDIUM",
    "TIMESTAMP_REJECTED": "LOW",
}

DEFAULT_RULES = {
    "correlation_window_seconds": 5,
    "duplicate_rfid_window_seconds": 30,
    "departure_min_speed_kmh": 8.0,
    "departure_min_moving_seconds": 45,
    "departure_min_distance_m": 150.0,
    "stationary_speed_kmh": 3.0,
    "geofence_latitude": None,
    "geofence_longitude": None,
    "geofence_radius_m": 200.0,
    "drop_location_radius_m": 300.0,
    "device_offline_minutes": 5,
    "max_future_skew_seconds": 120,
    "max_offline_sync_hours": 72,
}


def get_rules(db: Session, school_id: uuid.UUID) -> TransportRules:
    rules = db.scalars(select(TransportRules).where(TransportRules.school_id == school_id)).first()
    if rules is None:
        rules = TransportRules(school_id=school_id, **DEFAULT_RULES)
        db.add(rules)
        db.flush()
    return rules


def rules_payload(rules: TransportRules) -> dict:
    return {key: getattr(rules, key) for key in DEFAULT_RULES}


@dataclass
class IncomingEvent:
    event_uid: str
    event_type: str  # RFID | IR | GPS | IGNITION | HEARTBEAT | SENSOR_ERROR
    timestamp: datetime
    tag_id: str | None = None
    direction: str | None = None  # ENTRY | EXIT (IR)
    latitude: float | None = None
    longitude: float | None = None
    speed_kmh: float | None = None
    ignition_on: bool | None = None
    error_code: str | None = None
    message: str | None = None


class SensorProcessor:
    def __init__(self, db: Session, school_id: uuid.UUID, *, now: datetime | None = None):
        self.db = db
        self.school = db.get(School, school_id)
        self.school_id = school_id
        self.rules = get_rules(db, school_id)
        self.now = ts.as_utc(now) or datetime.now(UTC)

    # ------------------------------------------------------------------ ingest
    def ingest(self, bus: Bus, events: list[IncomingEvent], *, device: BusDevice | None = None,
               source: str = "DEVICE", is_simulated: bool = False, write_gps: bool = True,
               detect_late_sync: bool = True) -> list[dict]:
        source_key = device.device_code if device else f"{source.lower()}:{bus.id}"
        outcome: dict[str, dict | SensorEvent] = {}
        latest: datetime | None = None
        for incoming in sorted(events, key=lambda item: ts.as_utc(item.timestamp)):
            moment = ts.as_utc(incoming.timestamp)
            existing = self.db.scalars(select(SensorEvent.id).where(
                SensorEvent.source_key == source_key, SensorEvent.event_uid == incoming.event_uid)).first()
            if existing is not None or incoming.event_uid in outcome:
                outcome.setdefault(incoming.event_uid, {"event_id": incoming.event_uid, "status": "DUPLICATE",
                                                        "sensor_event_id": str(existing) if existing else None})
                continue
            raw = SensorEvent(
                school_id=self.school_id, event_uid=incoming.event_uid, source_key=source_key,
                device_id=device.id if device else None, bus_id=bus.id, event_type=self._raw_type(incoming),
                rfid_tag=incoming.tag_id, direction=incoming.direction, sensor_timestamp=moment, received_at=self.now,
                latitude=incoming.latitude, longitude=incoming.longitude, speed_kmh=incoming.speed_kmh,
                ignition_on=incoming.ignition_on, is_simulated=is_simulated,
                is_late_sync=detect_late_sync and self.now - moment > LATE_SYNC_AFTER, source=source,
                processing_status="RECEIVED",
                details={k: v for k, v in (("error_code", incoming.error_code), ("message", incoming.message)) if v},
            )
            self.db.add(raw)
            self.db.flush()
            rejection = self._timestamp_problem(moment)
            if rejection:
                raw.processing_status = rejection
                self._raise("TIMESTAMP_REJECTED", f"ts:{raw.id}", moment, bus=bus, device=device, event=raw,
                            message=f"{raw.event_type} event rejected: {rejection.replace('_', ' ').lower()}.",
                            simulated=is_simulated)
                outcome[incoming.event_uid] = raw
                continue
            self._process(raw, bus, device, incoming, write_gps)
            latest = max(latest, moment) if latest else moment
            outcome[incoming.event_uid] = raw
        if device is not None:
            device.last_seen_at = self.now
            if latest and (device.last_event_at is None or latest > ts.as_utc(device.last_event_at)):
                device.last_event_at = latest
        if latest:
            self.sweep_bus(bus, latest)
        self.db.flush()
        # Report final statuses (an RFID read becomes CORRELATED once its IR crossing arrives later in the batch).
        results = []
        for incoming in events:
            item = outcome[incoming.event_uid]
            if isinstance(item, SensorEvent):
                item = {"event_id": incoming.event_uid, "status": item.processing_status, "sensor_event_id": str(item.id),
                        "student_id": str(item.student_id) if item.student_id else None}
            results.append(item)
        return results

    @staticmethod
    def _raw_type(incoming: IncomingEvent) -> str:
        if incoming.event_type == "RFID":
            return "RFID_DETECTED"
        if incoming.event_type == "IR":
            return "IR_ENTRY_DETECTED" if incoming.direction == "ENTRY" else "IR_EXIT_DETECTED"
        if incoming.event_type == "IGNITION":
            return "IGNITION_ON" if incoming.ignition_on else "IGNITION_OFF"
        return incoming.event_type

    def _timestamp_problem(self, moment: datetime) -> str | None:
        if moment > self.now + timedelta(seconds=self.rules.max_future_skew_seconds):
            return "REJECTED_FUTURE_TIMESTAMP"
        if moment < self.now - timedelta(hours=self.rules.max_offline_sync_hours):
            return "REJECTED_TOO_OLD"
        return None

    # ----------------------------------------------------------------- routing
    def _process(self, raw: SensorEvent, bus: Bus, device: BusDevice | None, incoming: IncomingEvent,
                 write_gps: bool) -> None:
        moment = raw.sensor_timestamp
        session = self._session_for(bus, moment, raw.is_simulated)
        raw.session_id = session.id
        has_telemetry = incoming.latitude is not None or incoming.speed_kmh is not None or incoming.ignition_on is not None
        if has_telemetry:
            self._telemetry(session, bus, moment, incoming, raw, write_gps, device)
        raw.is_moving = session.is_moving
        if raw.ignition_on is None:
            raw.ignition_on = session.ignition_on
        if raw.latitude is None and session.last_latitude is not None:
            raw.latitude, raw.longitude = session.last_latitude, session.last_longitude

        if incoming.event_type == "RFID":
            self._on_rfid(raw, bus, session)
        elif incoming.event_type == "IR":
            self._on_ir(raw, bus, session)
        elif incoming.event_type == "SENSOR_ERROR":
            raw.processing_status = "SENSOR_ERROR"
            if device is not None:
                device.last_error = (incoming.error_code or "ERROR") + (f": {incoming.message}" if incoming.message else "")
            self._raise("SENSOR_ERROR", f"err:{bus.id}:{session.trip_date}:{incoming.error_code or 'GENERIC'}", moment,
                        bus=bus, device=device, session=session, event=raw,
                        message=f"Device reported {incoming.error_code or 'an error'}: {incoming.message or ''}".strip(),
                        simulated=raw.is_simulated)
        else:
            raw.processing_status = "PROCESSED"
        self._refresh_session_state(session)

    def _session_for(self, bus: Bus, moment: datetime, simulated: bool) -> BusTripSession:
        local = moment.astimezone(ts.school_zone(self.school))
        trip_date, direction = local.date(), ts.direction_for(local)
        session = self.db.scalars(
            select(BusTripSession).where(BusTripSession.bus_id == bus.id, BusTripSession.trip_date == trip_date,
                                         BusTripSession.direction == direction)
            .order_by(BusTripSession.created_at.desc()).limit(1)
        ).first()
        if session is None or session.completed_at is not None:
            previous = session
            route = self.db.scalars(select(TransportRoute).where(TransportRoute.bus_id == bus.id,
                                                                 TransportRoute.deleted_at.is_(None))).first()
            session = BusTripSession(school_id=self.school_id, bus_id=bus.id, route_id=route.id if route else None,
                                     trip_date=trip_date, direction=direction, state=SessionState.PARKED.value,
                                     is_simulated=simulated)
            if previous is not None:
                session.ignition_on = previous.ignition_on
                session.last_latitude, session.last_longitude = previous.last_latitude, previous.last_longitude
            else:
                last = self.db.scalars(select(BusTripSession).where(BusTripSession.bus_id == bus.id)
                                       .order_by(BusTripSession.last_event_at.desc()).limit(1)).first()
                if last is not None:
                    session.ignition_on = last.ignition_on
                    session.last_latitude, session.last_longitude = last.last_latitude, last.last_longitude
            self.db.add(session)
            self.db.flush()
        return session

    # --------------------------------------------------------------- telemetry
    def _telemetry(self, session: BusTripSession, bus: Bus, moment: datetime, incoming: IncomingEvent,
                   raw: SensorEvent, write_gps: bool, device: BusDevice | None) -> None:
        rules = self.rules
        previous_at = ts.as_utc(session.last_event_at)
        previous_point = (session.last_latitude, session.last_longitude) if session.last_latitude is not None else None
        if incoming.ignition_on is not None:
            session.ignition_on = incoming.ignition_on
            if device is not None:
                device.last_ignition_on = incoming.ignition_on
        speed = incoming.speed_kmh
        if incoming.latitude is not None and incoming.longitude is not None:
            if speed is None and previous_point and previous_at and moment > previous_at:
                metres = ts.haversine_km(*previous_point, incoming.latitude, incoming.longitude) * 1000
                speed = metres / (moment - previous_at).total_seconds() * 3.6
            session.last_latitude, session.last_longitude = incoming.latitude, incoming.longitude
            if device is not None:
                device.last_gps_at = moment
            if write_gps:
                self.db.add(GpsLocation(school_id=self.school_id, bus_id=bus.id, latitude=incoming.latitude,
                                        longitude=incoming.longitude, speed_kmh=speed, gps_timestamp=moment,
                                        source="SIMULATOR" if raw.is_simulated else "DEVICE"))
        if speed is not None:
            session.last_speed_kmh = speed
            raw.speed_kmh = speed
        if previous_at is None or moment >= previous_at:
            session.last_event_at = moment

        ignition_off = session.ignition_on is False
        if speed is not None:
            if not ignition_off and speed >= rules.departure_min_speed_kmh:
                if not session.is_moving:
                    session.is_moving = True
                    session.moving_since = moment
                    origin = previous_point or (session.last_latitude, session.last_longitude)
                    session.moving_origin_latitude, session.moving_origin_longitude = origin
            elif speed < rules.stationary_speed_kmh:
                session.is_moving = False
                session.moving_since = None
        if ignition_off:
            session.is_moving = False
            session.moving_since = None

        self._verify_departure(session, moment)
        self._maybe_complete(session, moment)

    def _in_geofence(self, lat: float | None, lng: float | None) -> bool:
        rules = self.rules
        if rules.geofence_latitude is None or rules.geofence_longitude is None or lat is None or lng is None:
            return False
        return ts.haversine_km(rules.geofence_latitude, rules.geofence_longitude, lat, lng) * 1000 <= rules.geofence_radius_m

    def _movement_verified(self, session: BusTripSession, moment: datetime, since: datetime,
                           origin: tuple[float | None, float | None]) -> bool:
        rules = self.rules
        if not session.is_moving or session.ignition_on is False or session.moving_since is None:
            return False
        start = max(ts.as_utc(session.moving_since), since)
        if (moment - start).total_seconds() < rules.departure_min_moving_seconds:
            return False
        if session.last_latitude is None or origin[0] is None:
            return False
        if ts.haversine_km(origin[0], origin[1], session.last_latitude, session.last_longitude) * 1000 \
                < rules.departure_min_distance_m:
            return False
        return not self._in_geofence(session.last_latitude, session.last_longitude)

    def _verify_departure(self, session: BusTripSession, moment: datetime) -> None:
        origin = (session.moving_origin_latitude, session.moving_origin_longitude)
        if session.moving_since is None or not self._movement_verified(session, moment, ts.as_utc(session.moving_since),
                                                                       origin):
            return
        segment_verified = session.last_departure_at and ts.as_utc(session.last_departure_at) >= ts.as_utc(session.moving_since)
        if not segment_verified:
            session.last_departure_at = moment
            if session.departure_verified_at is None:
                session.departure_verified_at = moment
                self._derived("TRIP_STARTED", moment, bus_id=session.bus_id, session=session,
                              details={"direction": session.direction})
        for presence in self.db.scalars(select(StudentBusPresence).where(
                StudentBusPresence.session_id == session.id,
                StudentBusPresence.state == PresenceState.BOARDING_PENDING.value)).all():
            entered = ts.as_utc(presence.last_entry_at)
            entry_origin = (presence.entry_latitude, presence.entry_longitude) if presence.entry_latitude is not None \
                else origin
            if entered and entered <= moment and self._movement_verified(session, moment, entered, entry_origin):
                self._confirm_boarding(presence, session, moment)

    def _maybe_complete(self, session: BusTripSession, moment: datetime) -> None:
        if session.departure_verified_at is None or session.completed_at is not None or session.is_moving:
            return
        onboard = self.db.scalars(select(StudentBusPresence).where(
            StudentBusPresence.session_id == session.id,
            StudentBusPresence.state == PresenceState.BOARDED.value)).all()
        parked_at_school = self._in_geofence(session.last_latitude, session.last_longitude) and not onboard
        if session.ignition_on is not False and not parked_at_school:
            return
        session.completed_at = moment
        self._derived("TRIP_COMPLETED", moment, bus_id=session.bus_id, session=session,
                      details={"students_without_drop": len(onboard)})
        bus = self.db.get(Bus, session.bus_id)
        for presence in onboard:
            presence.state = PresenceState.AWAITING_DROP_VERIFICATION.value
            presence.note = "Trip ended without a detected exit"
            self._sync_journey(presence)
            trip = self.db.get(StudentTrip, presence.trip_id) if presence.trip_id else None
            if trip is not None:
                trip.drop_verification = "NEEDS_REVIEW"
            self._raise("DROP_NOT_VERIFIED", f"drop:{presence.id}", moment, student_id=presence.student_id, bus=bus,
                        session=session, presence=presence, simulated=session.is_simulated,
                        message="Trip completed but no exit was detected for this student.")

    # --------------------------------------------------------- RFID / IR pairing
    def _window(self) -> timedelta:
        return timedelta(seconds=self.rules.correlation_window_seconds)

    def _on_rfid(self, raw: SensorEvent, bus: Bus, session: BusTripSession) -> None:
        tag = self.db.scalars(select(RfidTag).where(RfidTag.school_id == self.school_id, RfidTag.tag_code == raw.rfid_tag,
                                                    RfidTag.deleted_at.is_(None))).first()
        student = self.db.get(Student, tag.student_id) if tag else None
        if student is None or student.deleted_at is not None:
            raw.processing_status = "UNKNOWN_TAG"
            raw.event_type = "UNKNOWN_STUDENT"
            self._raise("UNKNOWN_RFID", f"tag:{raw.rfid_tag}:{session.trip_date}", raw.sensor_timestamp, bus=bus,
                        session=session, event=raw, simulated=raw.is_simulated,
                        message=f"Tag {raw.rfid_tag} is not registered to any student.")
            return
        raw.student_id = student.id
        tag.last_seen_at = raw.sensor_timestamp
        partner = self._find_partner(bus, raw, ("IR_ENTRY_DETECTED", "IR_EXIT_DETECTED"), ("AWAITING_RFID",))
        if partner is not None:
            self._pair(raw, partner, student, bus, session)
            return
        recent = self.db.scalars(select(SensorEvent.id).where(
            SensorEvent.bus_id == bus.id, SensorEvent.student_id == student.id, SensorEvent.id != raw.id,
            SensorEvent.event_type == "RFID_DETECTED",
            SensorEvent.sensor_timestamp >= raw.sensor_timestamp - timedelta(seconds=self.rules.duplicate_rfid_window_seconds),
            SensorEvent.sensor_timestamp <= raw.sensor_timestamp).limit(1)).first()
        raw.processing_status = "DUPLICATE_READ" if recent else "AWAITING_IR"

    def _on_ir(self, raw: SensorEvent, bus: Bus, session: BusTripSession) -> None:
        partner = self._find_partner(bus, raw, ("RFID_DETECTED",), ("AWAITING_IR", "DUPLICATE_READ"))
        if partner is None:
            raw.processing_status = "AWAITING_RFID"
            return
        self._pair(partner, raw, self.db.get(Student, partner.student_id), bus, session)

    def _find_partner(self, bus: Bus, raw: SensorEvent, types: tuple[str, ...], statuses: tuple[str, ...]) -> SensorEvent | None:
        window = self._window()
        candidates = self.db.scalars(select(SensorEvent).where(
            SensorEvent.bus_id == bus.id, SensorEvent.id != raw.id, SensorEvent.event_type.in_(types),
            SensorEvent.processing_status.in_(statuses),
            SensorEvent.sensor_timestamp >= raw.sensor_timestamp - window,
            SensorEvent.sensor_timestamp <= raw.sensor_timestamp + window)).all()
        if not candidates:
            return None
        return min(candidates, key=lambda event: (abs((ts.as_utc(event.sensor_timestamp) - raw.sensor_timestamp)
                                                     .total_seconds()), ts.as_utc(event.sensor_timestamp)))

    def _pair(self, rfid: SensorEvent, ir: SensorEvent, student: Student, bus: Bus, session: BusTripSession) -> None:
        rfid.processing_status = ir.processing_status = "CORRELATED"
        rfid.correlated_event_id, ir.correlated_event_id = ir.id, rfid.id
        ir.student_id = student.id
        moment = ts.as_utc(ir.sensor_timestamp)
        point = (ir.latitude, ir.longitude) if ir.latitude is not None else (rfid.latitude, rfid.longitude)
        presence = self._crossing(student, bus, session, "ENTRY" if ir.event_type == "IR_ENTRY_DETECTED" else "EXIT",
                                  moment, point, ir.is_simulated or rfid.is_simulated)
        if presence is not None:
            rfid.presence_id = ir.presence_id = presence.id

    # -------------------------------------------------------- presence machine
    def _assigned(self, student_id: uuid.UUID) -> tuple[StudentTransportAssignment | None, TransportRoute | None]:
        assignment = self.db.scalars(select(StudentTransportAssignment)
                                     .where(StudentTransportAssignment.student_id == student_id)).first()
        route = self.db.get(TransportRoute, assignment.route_id) if assignment else None
        return assignment, route

    def _crossing(self, student: Student, bus: Bus, session: BusTripSession, direction: str, moment: datetime,
                  point: tuple[float | None, float | None], simulated: bool) -> StudentBusPresence | None:
        presence = self.db.scalars(select(StudentBusPresence).where(
            StudentBusPresence.session_id == session.id, StudentBusPresence.student_id == student.id)).first()
        if direction == "ENTRY":
            return self._entry(student, bus, session, presence, moment, point, simulated)
        return self._exit(student, bus, session, presence, moment, point, simulated)

    def _entry(self, student, bus, session, presence, moment, point, simulated) -> StudentBusPresence:
        if presence is None:
            _, route = self._assigned(student.id)
            assigned_bus_id = route.bus_id if route else None
            presence = StudentBusPresence(
                school_id=self.school_id, session_id=session.id, student_id=student.id, bus_id=bus.id,
                assigned_bus_id=assigned_bus_id, trip_date=session.trip_date, direction=session.direction,
                state=PresenceState.BOARDING_PENDING.value, is_unexpected_bus=assigned_bus_id != bus.id,
                entry_count=0, exit_count=0, cancelled_count=0, first_entry_at=moment, is_simulated=simulated,
            )
            self.db.add(presence)
            self.db.flush()
        elif presence.state == PresenceState.BOARDED.value:
            presence.entry_count += 1
            self._derived("ENTRY_IGNORED", moment, presence=presence, session=session,
                          details={"reason": "Already confirmed on board; exit was not detected before this entry"})
            return presence
        presence.entry_count += 1
        presence.state = PresenceState.BOARDING_PENDING.value
        presence.last_entry_at = moment
        presence.entry_latitude, presence.entry_longitude = point
        presence.last_exit_at = presence.drop_confirmed_at = None
        presence.note = None
        self._derived("BOARDING_PENDING", moment, presence=presence, session=session)
        if presence.is_unexpected_bus:
            assigned = self.db.get(Bus, presence.assigned_bus_id) if presence.assigned_bus_id else None
            self._derived("UNEXPECTED_BUS", moment, presence=presence, session=session,
                          details={"assigned_bus": assigned.bus_code if assigned else None, "actual_bus": bus.bus_code})
            self._raise("UNEXPECTED_BUS", f"unexpected:{presence.id}", moment, student_id=student.id, bus=bus,
                        session=session, presence=presence, simulated=simulated,
                        message=f"{student.first_name} {student.last_name} entered {bus.bus_code}; assigned bus is "
                                f"{assigned.bus_code if assigned else 'not set'}.",
                        details={"assigned_bus": assigned.bus_code if assigned else None, "actual_bus": bus.bus_code,
                                 "verification": "PENDING"})
        self._sync_journey(presence)
        # Entering a bus that is already on a verified, moving segment still waits for sustained movement.
        self._verify_departure(session, moment)
        return presence

    def _exit(self, student, bus, session, presence, moment, point, simulated) -> StudentBusPresence | None:
        if presence is None:
            if session.departure_verified_at is not None:
                presence = StudentBusPresence(
                    school_id=self.school_id, session_id=session.id, student_id=student.id, bus_id=bus.id,
                    trip_date=session.trip_date, direction=session.direction,
                    state=PresenceState.SENSOR_VERIFICATION_REQUIRED.value, entry_count=0, exit_count=1,
                    cancelled_count=0, last_exit_at=moment, exit_latitude=point[0], exit_longitude=point[1],
                    is_simulated=simulated, note="Exit detected on a verified trip without a detected entry")
                self.db.add(presence)
                self.db.flush()
                self._raise("BOARDING_NOT_VERIFIED", f"noentry:{presence.id}", moment, student_id=student.id, bus=bus,
                            session=session, presence=presence, simulated=simulated,
                            message="Student exited a travelling bus but their boarding was never detected.")
                self._sync_journey(presence)
            return presence
        presence.exit_count += 1
        state = presence.state
        if state == PresenceState.BOARDING_PENDING.value:
            presence.state = PresenceState.BOARDING_CANCELLED.value
            presence.cancelled_count += 1
            presence.last_exit_at = moment
            presence.exit_latitude, presence.exit_longitude = point
            self._derived("BOARDING_CANCELLED", moment, presence=presence, session=session,
                          details={"reason": "Exited before the trip departure was verified"})
            self._raise("CANCELLED_PARKED_ENTRY", f"cancel:{presence.id}", moment, student_id=student.id, bus=bus,
                        session=session, presence=presence, simulated=simulated,
                        message=f"{student.first_name} {student.last_name} entered and left {bus.bus_code} before "
                                "departure. No boarding was recorded.")
            self._resolve_system(f"unexpected:{presence.id}", "Entry cancelled before departure; no journey made")
            self._sync_journey(presence)
            return presence
        if state != PresenceState.BOARDED.value:
            self._derived("EXIT_IGNORED", moment, presence=presence, session=session,
                          details={"reason": f"Exit while presence state is {state}"})
            return presence

        presence.last_exit_at = moment
        presence.exit_latitude, presence.exit_longitude = point
        trip = self.db.get(StudentTrip, presence.trip_id) if presence.trip_id else None
        if trip is not None:
            trip.dropped_at = moment
            trip.drop_latitude, trip.drop_longitude = point
            trip.status = TripStatus.COMPLETED.value
        expected = self._expected_drop_point(student.id, session)
        if session.is_moving:
            verdict, reason = "DROP_WHILE_MOVING", "Exit detected while the bus was moving."
        elif point[0] is None:
            verdict, reason = "DROP_NOT_VERIFIED", "No GPS position was available when the student exited."
        elif expected is None:
            verdict, reason = "DROP_NOT_VERIFIED", "No expected drop location is configured for this student."
        else:
            distance = ts.haversine_km(expected[0], expected[1], point[0], point[1]) * 1000
            verdict = None if distance <= self.rules.drop_location_radius_m else "UNEXPECTED_DROP_LOCATION"
            reason = f"Dropped {round(distance)} m from the expected location."
        if verdict is None:
            presence.state = PresenceState.DROP_CONFIRMED.value
            presence.drop_confirmed_at = moment
            if trip is not None:
                trip.drop_verification = "CONFIRMED"
            self._derived("DROP_CONFIRMED", moment, presence=presence, session=session, details={"note": reason})
        else:
            presence.state = PresenceState.AWAITING_DROP_VERIFICATION.value
            presence.note = reason
            if trip is not None:
                trip.drop_verification = "NEEDS_REVIEW"
            self._derived("DROP_PENDING", moment, presence=presence, session=session, details={"reason": reason})
            self._raise(verdict, f"drop:{presence.id}", moment, student_id=student.id, bus=bus, session=session,
                        presence=presence, simulated=simulated, message=reason)
        self._sync_journey(presence)
        self._maybe_complete(session, moment)
        return presence

    def _expected_drop_point(self, student_id: uuid.UUID, session: BusTripSession) -> tuple[float, float] | None:
        if session.direction == TripDirection.MORNING.value:
            if self.rules.geofence_latitude is None:
                return None
            return self.rules.geofence_latitude, self.rules.geofence_longitude
        assignment, _ = self._assigned(student_id)
        if assignment is None or assignment.drop_latitude is None:
            return None
        return assignment.drop_latitude, assignment.drop_longitude

    def _confirm_boarding(self, presence: StudentBusPresence, session: BusTripSession, moment: datetime) -> None:
        presence.state = PresenceState.BOARDED.value
        presence.boarding_confirmed_at = moment
        assignment, assigned_route = self._assigned(presence.student_id)
        actual_route = self.db.scalars(select(TransportRoute).where(TransportRoute.bus_id == presence.bus_id,
                                                                    TransportRoute.deleted_at.is_(None))).first()
        morning = session.direction == TripDirection.MORNING.value
        trip = self.db.scalars(select(StudentTrip).where(
            StudentTrip.student_id == presence.student_id, StudentTrip.trip_date == session.trip_date,
            StudentTrip.direction == session.direction)).first()
        if trip is None:
            trip = StudentTrip(school_id=self.school_id, student_id=presence.student_id, trip_date=session.trip_date,
                               direction=session.direction)
            self.db.add(trip)
        school_name = self.school.name if self.school else "School"
        trip.bus_id = presence.bus_id
        trip.route_id = actual_route.id if actual_route else None
        trip.assigned_bus_id = presence.assigned_bus_id
        trip.assigned_route_id = assigned_route.id if assigned_route else None
        trip.is_unexpected_bus = presence.is_unexpected_bus
        trip.status = TripStatus.BOARDED.value
        trip.scheduled_time = (assignment.pickup_time if morning else assignment.drop_time) if assignment else None
        trip.pickup_location = (assignment.pickup_location if assignment else None) if morning else school_name
        trip.drop_location = school_name if morning else (assignment.drop_location if assignment else None)
        trip.boarded_at = presence.last_entry_at
        trip.boarding_latitude, trip.boarding_longitude = presence.entry_latitude, presence.entry_longitude
        trip.dropped_at = trip.drop_latitude = trip.drop_longitude = None
        trip.boarding_verification = "CONFIRMED"
        trip.drop_verification = "PENDING"
        trip.source = "SIMULATOR" if presence.is_simulated else "SENSOR"
        self.db.flush()
        presence.trip_id = trip.id
        self._derived("BOARDING_CONFIRMED", moment, presence=presence, session=session,
                      details={"boarded_at": ts.iso_utc(presence.last_entry_at)})
        if presence.is_unexpected_bus:
            exception = self.db.scalars(select(TransportException).where(
                TransportException.school_id == self.school_id,
                TransportException.dedupe_key == f"unexpected:{presence.id}")).first()
            if exception is not None:
                exception.details = {**(exception.details or {}), "verification": "CONFIRMED"}
                exception.message = (exception.message or "") + " Journey confirmed on this bus."
        self._sync_journey(presence)

    def _sync_journey(self, presence: StudentBusPresence) -> None:
        """Keep the legacy single-row StudentJourney (used by Operations / parent app) in step with verified state."""
        mapping = {
            PresenceState.BOARDING_PENDING.value: "BOARDING_PENDING",
            PresenceState.BOARDING_CANCELLED.value: "WAITING_FOR_PICKUP",
            PresenceState.BOARDED.value: "IN_TRANSIT",
            PresenceState.AWAITING_DROP_VERIFICATION.value: "EXITED",
            PresenceState.DROP_CONFIRMED.value: "EXITED",
            PresenceState.SENSOR_VERIFICATION_REQUIRED.value: "BOARDING_PENDING",
        }
        journey = self.db.scalars(select(StudentJourney).where(StudentJourney.student_id == presence.student_id,
                                                               StudentJourney.school_id == self.school_id)).first()
        if journey is None:
            journey = StudentJourney(school_id=self.school_id, student_id=presence.student_id)
            self.db.add(journey)
        journey.bus_id = presence.bus_id
        journey.status = mapping[presence.state]
        journey.last_event_type = "SENSOR"
        if presence.state == PresenceState.BOARDED.value:
            journey.started_at = presence.last_entry_at
            journey.ended_at = None
        if presence.state in {PresenceState.DROP_CONFIRMED.value, PresenceState.AWAITING_DROP_VERIFICATION.value}:
            journey.ended_at = presence.last_exit_at

    # ------------------------------------------------------------ session state
    def _refresh_session_state(self, session: BusTripSession) -> None:
        if session.completed_at is not None:
            session.state = SessionState.COMPLETED.value
        elif session.departure_verified_at is not None:
            session.state = SessionState.TRAVELLING.value
        elif session.is_moving:
            session.state = SessionState.DEPARTURE_VERIFICATION.value
        elif self.db.scalars(select(StudentBusPresence.id).where(
                StudentBusPresence.session_id == session.id,
                StudentBusPresence.state == PresenceState.BOARDING_PENDING.value).limit(1)).first():
            session.state = SessionState.BOARDING_PENDING.value
        elif session.ignition_on:
            session.state = SessionState.PREPARATION.value
        else:
            session.state = SessionState.PARKED.value

    # ------------------------------------------------------------------ sweeps
    def sweep_bus(self, bus: Bus, clock: datetime) -> None:
        """Flag events that could not be correlated within the window (evaluated at sensor-time ``clock``)."""
        cutoff = clock - self._window()
        stale = self.db.scalars(select(SensorEvent).where(
            SensorEvent.bus_id == bus.id, SensorEvent.sensor_timestamp < cutoff,
            SensorEvent.processing_status.in_(("AWAITING_IR", "AWAITING_RFID", "DUPLICATE_READ")))).all()
        for event in stale:
            session = self.db.get(BusTripSession, event.session_id) if event.session_id else None
            day = session.trip_date if session else event.sensor_timestamp.date()
            if event.processing_status == "DUPLICATE_READ":
                event.processing_status = "DUPLICATE_IGNORED"
                self._raise("DUPLICATE_RFID", f"dup:{event.student_id}:{bus.id}:{day}", event.sensor_timestamp,
                            student_id=event.student_id, bus=bus, session=session, event=event,
                            simulated=event.is_simulated,
                            message="Repeated RFID reads were ignored; they were not treated as new boardings.")
            elif event.processing_status == "AWAITING_IR":
                event.processing_status = "UNPAIRED_RFID"
                self._raise("RFID_WITHOUT_IR", f"noir:{event.student_id}:{bus.id}:{day}", event.sensor_timestamp,
                            student_id=event.student_id, bus=bus, session=session, event=event,
                            simulated=event.is_simulated,
                            message="Student tag was read at the door but no IR entry/exit was detected.")
            else:
                event.processing_status = "UNIDENTIFIED_CROSSING"
                travelling = bool(session and session.departure_verified_at and not session.completed_at)
                self._raise("IR_WITHOUT_RFID", f"norfid:{event.id}" if travelling else f"norfid:{bus.id}:{day}",
                            event.sensor_timestamp, bus=bus, session=session, event=event, simulated=event.is_simulated,
                            severity="HIGH" if travelling else None,
                            message=f"A person was detected {'entering' if event.direction == 'ENTRY' else 'leaving'} "
                                    f"{bus.bus_code} without an RFID identification.")

    def sweep_school(self) -> None:
        """Time-based checks: uncorrelated events, device/GPS health, unfinished trips and stale pending boardings."""
        rules = self.rules
        offline_after = timedelta(minutes=rules.device_offline_minutes)
        today = ts.school_today(self.school, self.now)
        devices = {device.bus_id: device for device in self.db.scalars(select(BusDevice).where(
            BusDevice.school_id == self.school_id, BusDevice.deleted_at.is_(None)))}
        for bus in self.db.scalars(select(Bus).where(Bus.school_id == self.school_id)).all():
            device = devices.get(bus.id)
            clock = self.now if device is None or device.last_seen_at is None else min(self.now, ts.as_utc(device.last_seen_at))
            self.sweep_bus(bus, clock)
        for device in devices.values():
            active = self.db.scalars(select(BusTripSession).where(
                BusTripSession.bus_id == device.bus_id, BusTripSession.trip_date == today,
                BusTripSession.completed_at.is_(None), BusTripSession.departure_verified_at.is_not(None)).limit(1)).first()
            bus = self.db.get(Bus, device.bus_id)
            seen = ts.as_utc(device.last_seen_at)
            if seen is not None and self.now - seen > offline_after and active:
                self._raise("SENSOR_OFFLINE", f"offline:{device.id}:{today}", self.now, bus=bus, device=device,
                            simulated=device.is_simulator,
                            message=f"Device {device.device_code} has not reported for "
                                    f"{int((self.now - seen).total_seconds() // 60)} min.")
            gps_at = ts.as_utc(device.last_gps_at)
            if active and seen and self.now - seen <= offline_after and (gps_at is None or self.now - gps_at > offline_after):
                self._raise("GPS_OFFLINE", f"gps:{device.id}:{today}", self.now, bus=bus, device=device, session=active,
                            simulated=device.is_simulator, message="Device is online but GPS fixes have stopped.")
        for session in self.db.scalars(select(BusTripSession).where(
                BusTripSession.school_id == self.school_id, BusTripSession.trip_date < today,
                BusTripSession.completed_at.is_(None))).all():
            bus = self.db.get(Bus, session.bus_id)
            if session.departure_verified_at is not None:
                self._raise("INCOMPLETE_TRIP", f"incomplete:{session.id}", ts.as_utc(session.last_event_at) or self.now,
                            bus=bus, session=session, simulated=session.is_simulated,
                            message=f"{session.direction.title()} trip on {session.trip_date} never completed.")
            for presence in self.db.scalars(select(StudentBusPresence).where(
                    StudentBusPresence.session_id == session.id,
                    StudentBusPresence.state.in_(ACTIVE_PRESENCE))).all():
                kind = "BOARDING_NOT_VERIFIED" if presence.state == PresenceState.BOARDING_PENDING.value else "DROP_NOT_VERIFIED"
                presence.state = (PresenceState.SENSOR_VERIFICATION_REQUIRED.value if kind == "BOARDING_NOT_VERIFIED"
                                  else PresenceState.AWAITING_DROP_VERIFICATION.value)
                presence.note = "Day ended before the sensor events could be verified"
                self._raise(kind, f"{'board' if kind == 'BOARDING_NOT_VERIFIED' else 'drop'}:{presence.id}",
                            ts.as_utc(presence.last_entry_at) or self.now, student_id=presence.student_id, bus=bus,
                            session=session, presence=presence, simulated=presence.is_simulated,
                            message="The trip day ended while this student's sensor status was still unresolved.")
        self.db.flush()

    # ----------------------------------------------------------------- helpers
    def _derived(self, event_type: str, moment: datetime, *, presence: StudentBusPresence | None = None,
                 session: BusTripSession | None = None, bus_id: uuid.UUID | None = None,
                 details: dict[str, Any] | None = None) -> SensorEvent:
        event = SensorEvent(
            school_id=self.school_id, event_uid=uuid.uuid4().hex, source_key=f"system:{self.school_id}",
            bus_id=bus_id or (presence.bus_id if presence else (session.bus_id if session else None)),
            session_id=session.id if session else None, student_id=presence.student_id if presence else None,
            event_type=event_type, sensor_timestamp=moment, received_at=self.now,
            latitude=session.last_latitude if session else None, longitude=session.last_longitude if session else None,
            speed_kmh=session.last_speed_kmh if session else None, ignition_on=session.ignition_on if session else None,
            is_moving=session.is_moving if session else None,
            is_simulated=bool((presence and presence.is_simulated) or (session and session.is_simulated)),
            source="SYSTEM",
            processing_status=presence.state if presence else {"TRIP_STARTED": SessionState.TRAVELLING.value,
                                                                "TRIP_COMPLETED": SessionState.COMPLETED.value}.get(
                event_type, session.state if session else "PROCESSED"),
            presence_id=presence.id if presence else None, details=details,
        )
        self.db.add(event)
        return event

    def _raise(self, kind: str, key: str, moment: datetime, *, student_id: uuid.UUID | None = None, bus: Bus | None = None,
               device: BusDevice | None = None, session: BusTripSession | None = None,
               presence: StudentBusPresence | None = None, event: SensorEvent | None = None, message: str | None = None,
               details: dict[str, Any] | None = None, simulated: bool = False, severity: str | None = None) -> None:
        moment = ts.as_utc(moment)
        existing = self.db.scalars(select(TransportException).where(
            TransportException.school_id == self.school_id, TransportException.dedupe_key == key)).first()
        if existing is not None:
            existing.occurrences += 1
            existing.occurred_at = max(ts.as_utc(existing.occurred_at), moment)
            if message:
                existing.message = message[:500]
            return
        self.db.add(TransportException(
            school_id=self.school_id, exception_type=kind, severity=severity or EXCEPTION_SEVERITY.get(kind, "MEDIUM"),
            status="OPEN", dedupe_key=key, title=EXCEPTION_TITLES.get(kind, kind), message=(message or "")[:500] or None,
            student_id=student_id, bus_id=bus.id if bus else None, device_id=device.id if device else None,
            session_id=session.id if session else None, presence_id=presence.id if presence else None,
            sensor_event_id=event.id if event else None, occurred_at=moment, occurrences=1, is_simulated=simulated,
            details=details,
        ))
        self.db.flush()

    def _resolve_system(self, key: str, reason: str) -> None:
        exception = self.db.scalars(select(TransportException).where(
            TransportException.school_id == self.school_id, TransportException.dedupe_key == key,
            TransportException.status == "OPEN")).first()
        if exception is not None:
            exception.status = "RESOLVED"
            exception.resolution = "AUTO"
            exception.resolution_reason = reason
            exception.resolved_at = self.now
            exception.details = {**(exception.details or {}), "verification": "CANCELLED"}


def presence_status(presence: StudentBusPresence | None, session: BusTripSession | None) -> str:
    """Student-facing sensor status (spec list): derived from the presence state and the bus session."""
    if presence is None:
        return "NOT_YET_BOARDED"
    state = presence.state
    if state == PresenceState.BOARDING_PENDING.value:
        return "BOARDING_PENDING_VERIFICATION" if session and session.is_moving else "ENTRY_DETECTED"
    if state == PresenceState.BOARDED.value:
        if presence.is_unexpected_bus:
            return "UNEXPECTED_BUS"
        return "TRAVELLING" if session and session.is_moving else "BOARDED"
    return {
        PresenceState.BOARDING_CANCELLED.value: "BOARDING_CANCELLED",
        PresenceState.AWAITING_DROP_VERIFICATION.value: "AWAITING_DROP_VERIFICATION",
        PresenceState.DROP_CONFIRMED.value: "DROP_CONFIRMED",
        PresenceState.SENSOR_VERIFICATION_REQUIRED.value: "SENSOR_VERIFICATION_REQUIRED",
    }.get(state, state)


PRESENCE_STATUS_LABELS = {
    "NOT_YET_BOARDED": "Not yet boarded",
    "ENTRY_DETECTED": "Entry detected",
    "BOARDING_PENDING_VERIFICATION": "Boarding pending verification",
    "BOARDED": "Boarded",
    "TRAVELLING": "Travelling",
    "UNEXPECTED_BUS": "Unexpected bus",
    "EXIT_DETECTED": "Exit detected",
    "DROP_CONFIRMED": "Drop confirmed",
    "BOARDING_CANCELLED": "Boarding cancelled",
    "AWAITING_DROP_VERIFICATION": "Awaiting drop verification",
    "SENSOR_VERIFICATION_REQUIRED": "Sensor verification required",
}


def latest_presence_today(db: Session, student_id: uuid.UUID, today: date) -> tuple[
        StudentBusPresence | None, BusTripSession | None]:
    presence = db.scalars(select(StudentBusPresence).where(
        StudentBusPresence.student_id == student_id, StudentBusPresence.trip_date == today)
        .order_by(StudentBusPresence.updated_at.desc()).limit(1)).first()
    session = db.get(BusTripSession, presence.session_id) if presence else None
    return presence, session


__all__ = ["DEFAULT_RULES", "IncomingEvent", "PRESENCE_STATUS_LABELS", "SensorProcessor", "get_rules",
           "latest_presence_today", "presence_status", "rules_payload"]
