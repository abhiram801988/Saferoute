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
