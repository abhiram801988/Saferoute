# SafeRoute — Safe Journey. Happy Learning.

SafeRoute is a school transportation safety and tracking platform: student boarding and exit, actual bus used,
verified driver, GPS location and ETA, handover, delays, emergencies and safety incidents.

> **Prototype.** This is not a certified child safety system. All data is synthetic. Hardware (RFID, GPS, door
> sensors) is simulated; physical validation and pilot testing are separate milestones.

## Components

| Component | Folder | Owner | Status |
|---|---|---|---|
| Shared Backend (FastAPI) | `backend/` | School Admin / backend coordination | Day 1 foundation |
| School Admin Dashboard | `frontend/admin/` | School Admin / backend coordination | Login + dashboard |
| Parent Application | `frontend/parent/` | Parent app developer | Interactive demo — uses synthetic data |
| Driver Application | `frontend/driver/` | Driver module | Not started — uses `contracts/` |
| Shared contracts | `contracts/` | Everyone | OpenAPI + event envelope v1 |
| Hardware integration | `backend/app/integrations/` | Future | Placeholder |

## Quick start (Linux / macOS)

Prerequisites: Python 3.12+, Docker with Compose v2, Git. For Windows, see
[docs/DAY1_GUIDE.md](docs/DAY1_GUIDE.md#windows-setup-powershell).

```bash
python3.12 -m venv .venv && source .venv/bin/activate
pip install -r backend/requirements-dev.txt
cp .env.example .env            # then replace every <CHANGE_ME_...> value
docker compose up -d db         # PostgreSQL on 127.0.0.1:5432
(cd backend && alembic upgrade head)
python scripts/seed_synthetic_data.py
cd backend && uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

Open <http://127.0.0.1:8000/admin/> and sign in with `SEED_ADMIN_EMAIL` / `SEED_ADMIN_PASSWORD` from your `.env`.
Interactive API docs: <http://127.0.0.1:8000/docs>.
Open <http://127.0.0.1:8000/parent/> for the linked parent app, or use the **Parent app demo** link in the admin dashboard.
The parent portal uses Leaflet and OpenStreetMap, so no map API key is required.

## Tests

```bash
pytest                                   # uses a throwaway SQLite database
TEST_DATABASE_URL=postgresql+psycopg://<user>:<password>@127.0.0.1:5432/saferoute_test pytest   # PostgreSQL
pip-audit -r backend/requirements-dev.txt
ruff check backend tests scripts
```

Never point `TEST_DATABASE_URL` at the development database: tests drop and recreate all tables.

## Shared API contract

After any API change run `python scripts/export_contracts.py`, commit the updated `contracts/` files, and update
`CHANGELOG.md` and [docs/API_INTEGRATION.md](docs/API_INTEGRATION.md). Contract tests fail if the committed
contract is out of date.

## Documentation

- [Day 1 guide (stack, prerequisites, Windows commands, run & test, checklist)](docs/DAY1_GUIDE.md)
- [Architecture](docs/ARCHITECTURE.md) · [Database schema / ERD](docs/DATABASE_SCHEMA.md)
- [API integration guide](docs/API_INTEGRATION.md) · [Security](docs/SECURITY.md)
- [Requirements traceability](docs/REQUIREMENTS.md) · [Test plan](docs/TEST_PLAN.md)
- [Development progress](docs/DEVELOPMENT_PROGRESS.md) · [Changelog](CHANGELOG.md)
