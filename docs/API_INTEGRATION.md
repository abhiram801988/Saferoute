# API Integration Guide (Admin, Parent and Driver apps)

The source of truth is [`contracts/openapi.yaml`](../contracts/openapi.yaml) (OpenAPI 3.1, generated from the backend).
Live docs: `http://127.0.0.1:8000/docs`. Examples: [`contracts/examples/`](../contracts/examples/).

## Conventions

- Base path: `/api/v1`. Breaking changes require a new version (`/api/v2`); additive changes stay in v1.
- JSON only, UTF-8, timestamps in ISO 8601 UTC (`2026-11-28T07:30:00Z`), IDs are UUIDs.
- Unknown request fields are rejected (`422 VALIDATION_ERROR`).
- Every response carries an `X-Request-ID` header; quote it when reporting problems.

### Success envelope

```json
{ "success": true, "data": { }, "message": "Operation completed successfully", "request_id": "..." }
```

### Error envelope

```json
{ "success": false, "error": { "code": "INVALID_CREDENTIALS", "message": "Invalid email or password", "details": [] }, "request_id": "..." }
```

| HTTP | `error.code` | Meaning |
|---|---|---|
| 401 | `UNAUTHORIZED`, `INVALID_CREDENTIALS`, `INVALID_REFRESH_TOKEN` | Missing/invalid/expired token or bad login |
| 403 | `FORBIDDEN` | Authenticated, but the role or school is not allowed |
| 404 | `NOT_FOUND` | Unknown route or resource (planned: also returned for another school's objects) |
| 422 | `VALIDATION_ERROR` | Invalid input; `details` lists `field` and `message` |
| 429 | `TOO_MANY_REQUESTS` | Too many login attempts; wait and retry |
| 500 | `INTERNAL_ERROR` | Generic; details are only in server logs |

## Authentication

1. `POST /api/v1/auth/login` `{ "email", "password" }` → `access_token` (JWT, 15 min), `refresh_token`
   (opaque, 7 days), `user` (roles + school).
2. Send `Authorization: Bearer <access_token>` on every call.
3. On `401`, call `POST /api/v1/auth/refresh` `{ "refresh_token" }` **once**. It returns a new pair; the old refresh
   token stops working. Reusing an old refresh token revokes the whole session (theft protection), so never retry a
   refresh with the same token from two tabs/devices.
4. `POST /api/v1/auth/logout` `{ "refresh_token" }` with the bearer token revokes the session.
5. `GET /api/v1/auth/me` returns the current profile.

The access token contains `sub` (user id), `school_id`, `roles`. Clients may read roles for UI decisions, but the
backend always re-checks authorisation.

Roles: `SCHOOL_ADMIN`, `TRANSPORT_MANAGER`, `PARENT`, `DRIVER`, `ATTENDANT`.

## Current endpoints (v1, Day 1)

| Method | Path | Roles | Purpose |
|---|---|---|---|
| GET | `/api/v1/health` | public | Service and database status |
| POST | `/api/v1/auth/login` | public | Log in |
| POST | `/api/v1/auth/refresh` | public (refresh token) | Rotate tokens |
| POST | `/api/v1/auth/logout` | any authenticated | Log out |
| GET | `/api/v1/auth/me` | any authenticated | Current user |
| GET | `/api/v1/dashboard/summary` | `SCHOOL_ADMIN`, `TRANSPORT_MANAGER` | Admin dashboard counters |

Dashboard metrics that have no data source yet (journeys, alerts) are `null` and listed in `unavailable_metrics`.
Show them as "not available", never as `0`.

### Student search, profile & transport operations (`SCHOOL_ADMIN`, `TRANSPORT_MANAGER`)

| Method | Path | Purpose |
|---|---|---|
| GET | `/api/v1/students/search` | Search by name, ID, admission no., class, section, parent name/mobile, bus or route. Query: `q`, `class_name`, `section`, `bus_code`, `route_code`, `filter` (`present`, `absent`, `late`, `on_leave`, `not_marked`, `boarded`, `not_boarded`, `reached_school`, `dropped_off`, `travelling`, `unassigned`), `sort`, `order`, `page`, `size` |
| GET | `/api/v1/students/transport-summary` | Today's attendance/transport counts (dashboard cards) |
| GET | `/api/v1/students/{id}/profile` | Personal, parents, assigned route/bus/driver, today's attendance and trips, live bus, route stops |
| GET | `/api/v1/students/{id}/trips` | Travel history. Query: `date_from`, `date_to`, `bus_code`, `direction`, `exception` (`missed_boarding`, `missing_drop_confirmation`), `page`, `size` |
| PUT | `/api/v1/students/{id}/attendance` | Mark/correct school attendance (`PRESENT`, `ABSENT`, `LATE`, `ON_LEAVE`); never set by bus boarding |
| PUT / DELETE | `/api/v1/students/{id}/transport-assignment` | Assign a route (pickup/drop default to the primary parent's address) or remove it |
| POST | `/api/v1/students/{id}/trips/{trip_id}/handover` | Confirm parent/guardian handover after an evening drop |
| GET / POST | `/api/v1/transport-routes` | List / create transport routes |

"Today" and the morning/evening split use the school's timezone; timestamps are returned in UTC (`...Z`).
Live GPS is reported as unavailable when the bus has sent no location; non-`DEVICE` sources are flagged as simulated.

### RFID + IR bus devices

| Method | Path | Auth | Purpose |
|---|---|---|---|
| POST | `/api/v1/iot/events` | `X-Device-Id` + `X-Device-Key` headers | Batch of up to 500 events (live, or buffered while offline) |
| GET / POST | `/api/v1/iot/devices` | admin / `SCHOOL_ADMIN` | List devices with health / register a device (API key returned once) |
| POST | `/api/v1/iot/devices/{id}/rotate-key` | `SCHOOL_ADMIN` | Issue a new device key |
| DELETE | `/api/v1/iot/devices/{id}` | `SCHOOL_ADMIN` | Deactivate a device |

Event body: `event_id` (device-unique; resends are ignored), `event_type` (`RFID`, `IR`, `GPS`, `IGNITION`,
`HEARTBEAT`, `SENSOR_ERROR`), `timestamp` (with timezone), plus `tag_id` (RFID), `direction` `ENTRY`/`EXIT` (IR),
`latitude`/`longitude`/`speed_kmh`/`ignition_on` (telemetry). Each result reports `CORRELATED`, `AWAITING_IR`,
`DUPLICATE`, `UNKNOWN_TAG`, `REJECTED_FUTURE_TIMESTAMP`, `REJECTED_TOO_OLD`, and so on. Events are processed in sensor-time order, so
offline batches replay correctly and are flagged `is_late_sync`.

Verification rules (editable at `/monitoring/rules`):
- An RFID read and an IR crossing within the correlation window form one door crossing. Repeated reads are ignored.
- An entry stays **pending** until departure is verified. Departure needs ignition not off, speed ≥ threshold
  sustained for the minimum time, the minimum distance moved, and the bus outside the school/parking geofence.
- An exit before departure is verified **cancels** the entry: no trip is recorded and an exception is raised.
- An exit on a verified trip while the bus is stationary near the expected point is **drop confirmed**.
  Otherwise it is flagged for review: bus moving, far from the expected point, or no GPS.
- A different bus than assigned raises an `UNEXPECTED_BUS` exception and records the actual bus. The assignment is never changed.
- `POST /devices/events/rfid` and `/devices/events/gps` (manual/legacy) feed the same pipeline. A tap is pending, not boarded.

### Transport monitoring (`SCHOOL_ADMIN`, `TRANSPORT_MANAGER`)

`GET /monitoring/summary`, `/monitoring/events`, `/monitoring/presences`, `/monitoring/sessions`,
`/monitoring/exceptions`, `/monitoring/journeys` (`format=csv` to export, `month=YYYY-MM`, `view=unexpected|cancelled|incomplete`);
`POST /monitoring/exceptions/{id}/resolve` and `/monitoring/presences/{id}/correct` (reason required, audit logged);
`GET/PUT /monitoring/rules`; `GET /monitoring/simulator` and `POST /monitoring/simulator/{scenario}` (non-production
only, events labelled simulated).

## Real-time events (planned: `/ws/v1/events`)

All events use the versioned envelope in
[`contracts/event-schemas/event-envelope.v1.schema.json`](../contracts/event-schemas/event-envelope.v1.schema.json):
`schema_version`, `event_id` (idempotency key — drop duplicates), `event_type`, `school_id`, `timestamp`,
`sequence` (ordering per stream), `data`. See `contracts/examples/event_student_boarded.json`.

Parent clients will only receive events for their authorised children; driver clients only for their assigned trip.

## Planned endpoints (for Parent / Driver developers to review)

| Area | Endpoints (draft) |
|---|---|
| Parent | `GET /parent/children`, `GET /parent/children/{id}/journey`, `GET /parent/children/{id}/bus-location`, `GET /parent/notifications` |
| Driver | `GET /driver/trips/today`, `POST /driver/trips/{id}/start`, `POST /driver/trips/{id}/end`, `GET /driver/trips/{id}/manifest`, `POST /driver/emergency` |
| Admin | CRUD for `/students`, `/parents`, `/buses`, `/drivers`, `/routes`; `/journeys`, `/alerts`, `/verification-queue` |
| Devices | `POST /devices/events` (RFID/GPS/door, idempotent by `event_id`) |

## Change process

1. Change the backend code and its Pydantic schemas.
2. `python scripts/export_contracts.py` and review the diff in `contracts/`.
3. Update examples, contract tests, this guide and `CHANGELOG.md`.
4. Open a PR and tag the Parent and Driver app owners for review.
