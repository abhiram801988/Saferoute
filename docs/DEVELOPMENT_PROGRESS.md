# Development Progress

## Phase 1 · Day 1 — Foundation (2026-11-28)

**Done**
- Monorepo structure, Git repository (`main`), feature-branch workflow.
- FastAPI backend: config validation, standard response/error envelopes, request IDs, security headers.
- Auth: bcrypt passwords, JWT access tokens, rotating refresh tokens with reuse detection, logout, `/me`.
- RBAC and school-level isolation for all current endpoints; audit logging of auth events.
- PostgreSQL 16 via Docker Compose; Alembic migration `0001` (11 tables).
- Synthetic seed: 1 school, 100 students, 78 parents, 10 buses, 12 drivers, 1 admin.
- Admin Dashboard: login page, dashboard with live counts, system status, synthetic-data banner, responsive sidebar.
- Shared contract: OpenAPI 3.1, event envelope v1 JSON Schema, examples; contract tests.
- 60 automated tests passing on SQLite and PostgreSQL; pip-audit clean.
- CI workflow (tests on PostgreSQL, migration check, pip-audit, Gitleaks) — runs once a GitHub remote exists.
- Docs: architecture, ERD, Day 1 guide with Windows commands, API integration, security, test plan.

**Not done / open**
- No Git remote (GitHub or GitLab) yet, so CI has not run.
- Windows commands are written but not yet run on a Windows machine.
- Playwright UI tests not yet added.
- Parent/Driver teams have not yet reviewed the contract.

## Next (Phase 1 · Day 2+)

1. Student, parent, bus, driver CRUD APIs + admin pages (with soft delete and cross-school tests).
2. Routes, stops, student-to-bus assignments, bus-driver assignments.
3. Trips and journey state machine (assigned vs actual bus).
4. Device event ingestion + simulator (GPS, RFID, door) for 10 buses.
5. Live map (Leaflet) and WebSocket events.
