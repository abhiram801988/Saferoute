# Requirements Traceability

Status values: **Done**, **Partial**, **Planned**. Updated at each milestone.

| Area | Requirement (from the brief) | Status | Where |
|---|---|---|---|
| Architecture | Shared backend for Admin, Parent and Driver apps; no direct DB access by clients | Done | `docs/ARCHITECTURE.md` |
| Architecture | Versioned REST API `/api/v1`, OpenAPI as source of truth | Done | `contracts/openapi.yaml` |
| Architecture | WebSocket `/ws/v1/events` with versioned event envelope | Partial (envelope only) | `contracts/event-schemas/` |
| Auth | Login, short-lived access token, refresh rotation, logout | Done | `app/services/auth_service.py` |
| Auth | Roles: school admin, transport manager, parent, driver, attendant | Partial (roles exist; admin roles enforced) | `app/models/user.py` |
| Tenancy | One school never sees another school's data | Done for current endpoints | `app/core/deps.py`, repositories |
| Admin | Admin login and dashboard overview | Done | `frontend/admin/` |
| Admin | Manage students, parents, buses, drivers, routes | Planned | — |
| Data | 10 simulated buses, ≥100 synthetic students | Done | `scripts/seed_synthetic_data.py` |
| Data | Synthetic data only, clearly labelled in UI | Done | banner + `is_synthetic` |
| Journeys | Assigned bus separate from actual boarded bus | Planned | — |
| Detection | RFID read alone is not proof; possible → confirmed; ambiguous → verification queue | Planned | — |
| Detection | Duplicate, multi-bus overlap, walk-past, direction handling | Planned | — |
| GPS | Live location, ETA, stale GPS clearly marked | Planned | — |
| Safety | GPS arrival never confirms drop-off/handover | Planned (design rule recorded) | `docs/ARCHITECTURE.md` |
| Alerts | Delays, route deviation, emergency, unconfirmed passengers | Planned | — |
| Simulator | Development-only, disabled in production | Partial (forced off in production; simulator not built) | `app/config.py` |
| Security | RBAC, input validation, rate limiting, audit log, security headers, CORS allow-list | Done (foundation) | `docs/SECURITY.md` |
| Security | Encryption of sensitive data, retention, guardian consent | Planned (needs product/legal input) | `docs/SECURITY.md` |
| Quality | Automated tests, CI, contract tests | Done (foundation) | `tests/`, `.github/workflows/ci.yml` |
