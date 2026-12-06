# Changelog

All notable changes to SafeRoute and its shared API contract. Format: [Keep a Changelog](https://keepachangelog.com/).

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
