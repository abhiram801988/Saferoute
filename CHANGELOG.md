# Changelog

All notable changes to SafeRoute and its shared API contract. Format: [Keep a Changelog](https://keepachangelog.com/).

## [Unreleased]

### Added
- Student Search & profiles (Students page → "Search & profiles"): global search, filters, sorting, pagination and a
  complete student profile (overview, personal, parents, bus & route, live bus tracking, today's attendance,
  pickup & drop, travel history with date/bus/direction/exception filters).
- API: `/students/search`, `/students/transport-summary`, `/students/{id}/profile`, `/students/{id}/trips`,
  `/students/{id}/attendance`, `/students/{id}/transport-assignment`, `/students/{id}/trips/{trip_id}/handover`,
  `/transport-routes`, `/reference/india-locations`.
- Migrations `0003` (structured parent address) and `0004` (student date of birth, gender, roll number; tables
  `transport_routes`, `student_transport_assignments`, `student_attendance`, `student_trips`).
- Dashboard "Student attendance & transport today" cards linking to filtered student lists.
- Seed script `--transport-only`: synthetic routes, assignments and past-days attendance/trip history.
- RFID + IR automatic boarding/drop verification: device API (`/iot/events`, per-device keys, idempotent offline
  batches), RFID↔IR correlation, parked-bus filtering, trip departure verification (ignition, speed, duration,
  distance, geofence), unexpected-bus detection, drop location verification, exceptions with audited resolution,
  manual corrections, verification rules, and a test-mode simulator (12+ scenarios).
- Transport Monitoring page: live event table, student activity, exceptions, journeys report (daily/monthly, CSV
  export), bus trip lifecycle, devices, rules, simulator. Sensor summary cards on the dashboard. "Transportation
  activity" tab in the student profile.
- Migration `0005`: `bus_devices`, `sensor_events`, `bus_trip_sessions`, `student_bus_presence`,
  `transport_exceptions`, `transport_rules`; `student_trips` gains assigned/actual bus and route plus verification columns.

### Changed
- `POST /devices/events/rfid` no longer marks a student boarded instantly. A tap is an entry pending trip
  verification (`presence_state` in the response). Exiting a parked bus cancels it.
- RFID events record trips only after verification. School attendance remains independent of bus boarding.
- Parent phone must be a 10-digit Indian mobile; city must belong to the selected state; pincode is 6 digits.

## [0.1.0] — 2026-11-28

### Added
- API v1: `GET /health`, `POST /auth/login`, `POST /auth/refresh`, `POST /auth/logout`, `GET /auth/me`,
  `GET /dashboard/summary`.
- Standard success/error envelopes and error codes (see `docs/API_INTEGRATION.md`).
- Event envelope schema v1.0 (`contracts/event-schemas/event-envelope.v1.schema.json`).
- Database migration `0001`: schools, users, roles, user_roles, refresh_tokens, students, parents,
  student_parent_mappings, buses, drivers, audit_logs.
- School Admin Dashboard: login and overview pages.
- Synthetic seed data script.
