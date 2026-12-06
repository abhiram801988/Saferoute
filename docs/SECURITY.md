# Security Notes, Risks and Assumptions

## Implemented (Day 1)

| Control | Where |
|---|---|
| Passwords hashed with bcrypt (12 rounds); >72-byte passwords rejected | `app/core/security.py` |
| JWT access tokens (15 min) with issuer, audience, type and algorithm allow-list (HS256/384/512) | `app/core/security.py` |
| Opaque refresh tokens (7 days), stored as SHA-256, rotated on every use, reuse revokes the family | `app/services/auth_service.py` |
| JWT `school_id` must match the user's stored school; inactive/deleted users rejected | `app/core/deps.py` |
| Role checks per endpoint (`require_roles`) | `app/core/deps.py` |
| All tenant queries filter by `school_id` | `app/repositories/` |
| Login rate limit (default 10/min per client IP) | `app/core/rate_limit.py` |
| Generic login errors (no user enumeration); constant-time hash check for unknown users | `app/services/auth_service.py` |
| Standard error envelope; no stack traces or SQL details to clients | `app/core/errors.py` |
| Security headers, CSP for `/admin` (no inline scripts), HSTS in production, `no-store` on API | `app/core/middleware.py` |
| CORS explicit allow-list; `*` rejected at startup | `app/config.py` |
| Secrets only from environment; weak/placeholder JWT secret rejected at startup | `app/config.py` |
| Simulator forced off in production | `app/config.py` |
| Audit log for login, refresh, reuse detection, logout (no secrets) | `app/services/audit_service.py` |
| Frontend renders data with `textContent` only (no `innerHTML`) | `frontend/admin/js/` |
| Pinned dependencies, pinned image digest, pinned CI action SHAs, pip-audit and Gitleaks in CI | repo root |

## Known risks / open items

| Severity | Item | Plan |
|---|---|---|
| Medium | Tokens are kept in `sessionStorage`, so an XSS bug could steal them. CSP reduces the risk. | Move the refresh token to an `HttpOnly; Secure; SameSite=Strict` cookie with CSRF protection before pilot. |
| Medium | Rate limiter is in-memory, per process. | Use Redis (or the database) before running more than one backend instance. |
| Medium | No HTTPS locally. | Terminate TLS at a reverse proxy in every deployed environment; HSTS is already sent in production. |
| Low | No password reset, MFA or account lockout yet. | Add before pilot; MFA for admins. |
| Low | Personal data (names, phones) is not encrypted at column level. | Decide on column encryption / retention with the data-protection owner. |
| Open | Guardian consent, data retention periods and location-sharing rules are not defined. | Needs product/legal input. |

## Rules for contributors

- Never commit `.env` or real credentials. Use `FAKE-...` placeholders in tests.
- Never use real student, parent or driver data — synthetic only.
- Every new endpoint needs an auth dependency, a role check and a `school_id` filter, plus a test that another
  school's user gets `404`/`403`.
- Run `pre-commit install` once; Gitleaks scans each commit.
