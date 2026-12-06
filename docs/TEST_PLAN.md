# Test Plan

Run `pytest` from the repository root. Set `TEST_DATABASE_URL` to a **separate** PostgreSQL database to run the
same suite on PostgreSQL (CI does this). Tests use synthetic data and `FAKE-...` secrets only.

## Suites

| Suite | Folder | Covers |
|---|---|---|
| Unit | `tests/unit/` | Password hashing, JWT validation (expiry, issuer, audience, type, `alg=none`, wrong key), config validation, event envelope |
| Integration / API | `tests/integration/` | Login, refresh rotation and reuse detection, logout, `/me`, rate limiting, validation errors, audit logging, dashboard counts, health, static admin UI |
| Security | `tests/security/` | Security headers, CSP, CORS, tampered `school_id` claim, expired tokens, request-ID sanitising, no internal error details |
| Contract | `tests/contract/` | Committed `openapi.yaml` and event schema match the code; examples match response models; all paths under `/api/v1/` |
| UI / E2E | `tests/e2e/` | Planned: Playwright (login, dashboard, logout, role rejection) |
| Performance | — | Planned: Locust/k6 for GPS and event ingestion |

## Mandatory scenarios from the brief

| # | Scenario | Status |
|---|---|---|
| 11 | Administrator requests another school's data | Covered for the dashboard (`test_summary_counts_only_the_callers_school`, `test_token_with_tampered_school_claim_is_rejected`) |
| 10 | Unauthorised parent requests another student | Partial: a `PARENT` cannot call admin APIs (`test_parent_cannot_view_admin_summary`). Child-level checks come with the parent endpoints. |
| 1–9, 12–20 | Boarding, multi-bus RFID, GPS, route deviation, capacity, exit, emergency, reconnect, stale GPS, handover | Not started — need journeys, device events, simulator (Week 1–3) |

## Last run

| Date | Database | Result |
|---|---|---|
| 2026-11-28 | SQLite (temp file) | 60 passed |
| 2026-11-28 | PostgreSQL 16.16 (`saferoute_test`) | 60 passed |
| 2026-11-28 | `pip-audit -r backend/requirements-dev.txt` | No known vulnerabilities |
