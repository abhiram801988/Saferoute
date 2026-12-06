# Phase 1 · Day 1 Guide

Covers the Day 1 deliverables: architecture, stack, prerequisites, Windows commands, folder structure, Git setup,
API contract, ERD, FastAPI app, first Admin Dashboard page, run/test instructions and the completion checklist.

- Architecture diagram: [ARCHITECTURE.md](ARCHITECTURE.md)
- ERD: [DATABASE_SCHEMA.md](DATABASE_SCHEMA.md)
- Shared API contract: [`contracts/openapi.yaml`](../contracts/openapi.yaml) and [API_INTEGRATION.md](API_INTEGRATION.md)

## 1. Confirmed technology stack

| Area | Choice (pinned) | Notes |
|---|---|---|
| Language | Python 3.12 | Tested with 3.12.15 |
| API | FastAPI 0.165.0, Uvicorn 0.54.0 | REST `/api/v1`, OpenAPI 3.1 generated |
| Validation | Pydantic 2.14.4, pydantic-settings 2.16.3 | Strict request models |
| ORM / migrations | SQLAlchemy 2.1.9, Alembic 1.20.1 | |
| Database | PostgreSQL 16 (Docker, digest-pinned), psycopg 3.3.9 | PostGIS image when geospatial queries start |
| Auth | PyJWT 2.15.1, bcrypt 5.0.0 | 15-min access JWT, rotating refresh tokens |
| Admin UI | HTML5, CSS3, ES6+ JavaScript, Bootstrap 5.3.9, Bootstrap Icons 1.13.2 | No build step; served by FastAPI at `/admin` |
| Planned UI libs | Leaflet + OpenStreetMap tiles, Chart.js, WebSocket client | Added with live map / analytics |
| Tests | pytest 9.2.0, httpx 0.28.1, PyYAML 6.0.4 | Playwright added for UI/E2E tests |
| Lint | ruff 0.14.0 | `ruff check backend tests scripts` |
| Security tooling | pip-audit 2.10.1, Gitleaks 8.30.1 (pre-commit + CI) | |
| CI | GitHub Actions (`.github/workflows/ci.yml`) | Runs once a GitHub remote exists |

## 2. Development prerequisites

- Windows 10/11 (or Linux/macOS), 8 GB RAM, ~5 GB free disk
- Python 3.12+
- Git 2.40+
- Docker Desktop (WSL 2 backend on Windows) with Compose v2
- VS Code (recommended) with Python extension
- A modern browser (Edge, Chrome or Firefox)

## 3. Windows setup (PowerShell)

Run PowerShell as your normal user (not Administrator) unless `winget` asks for elevation.

```powershell
# 3.1 Install tools (skip any you already have)
winget install --id Python.Python.3.12 -e
winget install --id Git.Git -e
winget install --id Docker.DockerDesktop -e
winget install --id Microsoft.VisualStudioCode -e
# Restart PowerShell, start Docker Desktop once, then check:
python --version; git --version; docker --version; docker compose version

# 3.2 Get the code (unzip the delivered archive, or clone once a remote exists)
cd $HOME\source
Expand-Archive .\SafeRoute.zip -DestinationPath .   # or: git clone <remote-url> SafeRoute
cd SafeRoute

# 3.3 Python environment
py -3.12 -m venv .venv
# If activation is blocked: Set-ExecutionPolicy -Scope CurrentUser RemoteSigned
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r backend\requirements-dev.txt

# 3.4 Configuration: copy the example, then replace every <CHANGE_ME_...> value
Copy-Item .env.example .env
python -c "import secrets; print('POSTGRES_PASSWORD=' + secrets.token_urlsafe(24))"
python -c "import secrets; print('JWT_SECRET_KEY=' + secrets.token_urlsafe(48))"
notepad .env    # paste the generated values and choose SEED_ADMIN_PASSWORD (12+ characters)

# 3.5 Database
docker compose up -d db
docker compose ps          # wait until STATUS shows "healthy"
cd backend; alembic upgrade head; cd ..

# 3.6 Synthetic data (100 students, 10 buses, 12 drivers, 1 admin)
python scripts\seed_synthetic_data.py

# 3.7 Run the API + Admin Dashboard
cd backend
uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

Open <http://127.0.0.1:8000/admin/> and sign in with `SEED_ADMIN_EMAIL` / `SEED_ADMIN_PASSWORD` from `.env`.

Stop: `Ctrl+C` for Uvicorn, then `docker compose stop`. Reset the database (deletes all local data):
`docker compose down -v`.

### Optional: pre-commit secret scanning

```powershell
pip install pre-commit==4.3.0
pre-commit install
pre-commit run --all-files
```

## 4. Project folder structure

```text
SafeRoute/
├── backend/
│   ├── app/
│   │   ├── api/v1/          # health, auth, dashboard routes
│   │   ├── core/            # security, deps (auth/RBAC), errors, responses, middleware, rate limit
│   │   ├── events/          # versioned event envelope
│   │   ├── integrations/    # hardware / notification adapters (placeholder)
│   │   ├── models/          # SQLAlchemy models
│   │   ├── repositories/    # school-scoped queries
│   │   ├── schemas/         # Pydantic request/response models
│   │   ├── services/        # auth, dashboard, audit
│   │   ├── simulator/       # dev-only device simulator (placeholder)
│   │   ├── websocket/       # /ws/v1/events gateway (placeholder)
│   │   ├── config.py · database.py · main.py
│   ├── migrations/          # Alembic
│   ├── alembic.ini · requirements.txt · requirements-dev.txt
├── frontend/
│   ├── admin/               # School Admin Dashboard (login.html, index.html, css/, js/, assets/)
│   ├── parent/              # Parent Application (other developer)
│   └── driver/              # Driver Application (separate module)
├── contracts/               # openapi.yaml, event-schemas/, examples/
├── scripts/                 # seed_synthetic_data.py, export_contracts.py
├── tests/                   # unit/, integration/, contract/, security/, e2e/
├── docs/                    # this guide and other docs
├── .github/workflows/ci.yml
├── docker-compose.yml · .env.example · .pre-commit-config.yaml · pyproject.toml
└── README.md · CHANGELOG.md
```

## 5. Git repository setup

```powershell
git config --global core.autocrlf input     # .gitattributes keeps LF in the repo
git checkout main
git checkout -b feature/<short-name>        # all work happens on feature branches
git add <files>; git commit -m "feat: ..."
# Once a remote exists:
git remote add origin <remote-url>
git push -u origin feature/<short-name>     # then open a pull request into main
```

Branches: `main` (protected, PR + passing CI + review), `develop` (integration, optional), `feature/*`, `fix/*`.
`.env` is git-ignored; never commit it.

## 6. Run and test

```powershell
# All tests (throwaway SQLite database, no Docker needed)
pytest

# Same tests against PostgreSQL (separate database - tests drop all tables!)
docker exec saferoute-db psql -U saferoute -d saferoute -c "CREATE DATABASE saferoute_test"
$env:TEST_DATABASE_URL = "postgresql+psycopg://saferoute:<your POSTGRES_PASSWORD>@127.0.0.1:5432/saferoute_test"
pytest
Remove-Item Env:TEST_DATABASE_URL

# Lint and dependency vulnerabilities
ruff check backend tests scripts
pip-audit -r backend\requirements-dev.txt

# Regenerate the shared contract after API changes
python scripts\export_contracts.py
```

Manual smoke test:

```powershell
Invoke-RestMethod http://127.0.0.1:8000/api/v1/health
$login = Invoke-RestMethod -Method Post http://127.0.0.1:8000/api/v1/auth/login -ContentType application/json `
  -Body (@{ email = "admin@demo-school.example"; password = "<your SEED_ADMIN_PASSWORD>" } | ConvertTo-Json)
Invoke-RestMethod http://127.0.0.1:8000/api/v1/dashboard/summary `
  -Headers @{ Authorization = "Bearer $($login.data.access_token)" }
```

Expected summary: 100 students, 78 parents, 10 buses, 10 in service, 10 available drivers; journey and alert
metrics `null` (shown as `—` in the UI).

## 7. Day 1 completion checklist

| # | Item | Status |
|---|---|---|
| 1 | System architecture diagram | Done — `docs/ARCHITECTURE.md` |
| 2 | Confirmed technology stack | Done — section 1 |
| 3 | Development prerequisites | Done — section 2 |
| 4 | Windows installation commands | Written — section 3 (not yet run on a Windows machine) |
| 5 | Initial project folder structure | Done — section 4 |
| 6 | Git repository setup | Done locally (`main` + feature branch); no remote yet |
| 7 | Initial shared API contract | Done — `contracts/openapi.yaml`, event envelope v1, examples |
| 8 | Database ERD | Done — `docs/DATABASE_SCHEMA.md` |
| 9 | Basic FastAPI application | Done — health, auth, dashboard summary |
| 10 | First functional Admin Dashboard page | Done — login + dashboard with live counts |
| 11 | Run and test instructions | Done — section 6 |
| 12 | Automated tests | 60 tests passing on SQLite and PostgreSQL 16 |
| — | Parent/Driver apps | Not in scope — contract ready for them |
