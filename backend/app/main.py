"""SafeRoute FastAPI application entry point.

Run from the backend/ directory:  uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
"""

import logging

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import RedirectResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy import inspect, text

from app import __version__
from app.api.v1.router import api_router
from app.config import REPO_ROOT, get_settings
from app.core.errors import register_exception_handlers
from app.core.middleware import REQUEST_ID_HEADER, RequestContextMiddleware
from app.database import Base, get_engine

ADMIN_FRONTEND_DIR = REPO_ROOT / "frontend" / "admin"
PARENT_FRONTEND_DIR = REPO_ROOT / "frontend" / "parent"

# Columns added after the initial schema; backfilled on startup for databases not managed by Alembic.
ADDED_COLUMNS: dict[str, dict[str, str]] = {
    "parents": {
        "address_line": "VARCHAR(300)",
        "city": "VARCHAR(100)",
        "state": "VARCHAR(100)",
        "pincode": "VARCHAR(10)",
    },
    "students": {
        "date_of_birth": "DATE",
        "gender": "VARCHAR(16)",
        "roll_number": "VARCHAR(16)",
    },
    "student_trips": {
        "assigned_bus_id": "CHAR(32)",
        "assigned_route_id": "CHAR(32)",
        "is_unexpected_bus": "BOOLEAN NOT NULL DEFAULT FALSE",
        "boarding_verification": "VARCHAR(16)",
        "drop_verification": "VARCHAR(16)",
    },
}


def ensure_database_schema() -> None:
    engine = get_engine()
    existing = set(inspect(engine).get_table_names())
    missing = set(Base.metadata.tables) - existing
    if missing:
        logging.warning("Creating missing database tables: %s", sorted(missing))
        Base.metadata.create_all(bind=engine)
    for table, added in ADDED_COLUMNS.items():
        if table not in existing:
            continue
        columns = {column["name"] for column in inspect(engine).get_columns(table)}
        with engine.begin() as connection:
            for name, type_name in added.items():
                if name not in columns:
                    if engine.dialect.name == "postgresql":
                        type_name = type_name.replace("CHAR(32)", "UUID")
                    logging.warning("Adding missing column %s.%s", table, name)
                    connection.execute(text(f"ALTER TABLE {table} ADD COLUMN {name} {type_name}"))


def create_app() -> FastAPI:
    settings = get_settings()
    logging.basicConfig(level=logging.INFO)

    app = FastAPI(
        title="SafeRoute API",
        version=__version__,
        description="Shared backend for the SafeRoute School Admin Dashboard, Parent App and Driver App.",
        docs_url=None if settings.is_production else "/docs",
        redoc_url=None,
        openapi_url=None if settings.is_production else "/openapi.json",
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_allowed_origins,
        allow_credentials=False,
        allow_methods=["GET", "POST", "PATCH", "DELETE"],
        allow_headers=["Authorization", "Content-Type", REQUEST_ID_HEADER],
        expose_headers=[REQUEST_ID_HEADER],
    )
    app.add_middleware(RequestContextMiddleware, is_production=settings.is_production)

    @app.on_event("startup")
    def _startup_schema_check() -> None:
        ensure_database_schema()

    register_exception_handlers(app)
    app.include_router(api_router)

    if ADMIN_FRONTEND_DIR.is_dir():
        app.mount("/admin", StaticFiles(directory=ADMIN_FRONTEND_DIR, html=True), name="admin")
    if PARENT_FRONTEND_DIR.is_dir():
        app.mount("/parent", StaticFiles(directory=PARENT_FRONTEND_DIR, html=True), name="parent")

    @app.get("/", include_in_schema=False)
    def root() -> RedirectResponse:
        return RedirectResponse(url="/admin/")

    return app


app = create_app()
