"""SafeRoute FastAPI application entry point.

Run from the backend/ directory:  uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
"""

import logging

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import RedirectResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy import inspect

from app import __version__
from app.api.v1.router import api_router
from app.config import REPO_ROOT, get_settings
from app.core.errors import register_exception_handlers
from app.core.middleware import REQUEST_ID_HEADER, RequestContextMiddleware
from app.database import Base, get_engine

ADMIN_FRONTEND_DIR = REPO_ROOT / "frontend" / "admin"
PARENT_FRONTEND_DIR = REPO_ROOT / "frontend" / "parent"


def ensure_database_schema() -> None:
    engine = get_engine()
    inspector = inspect(engine)
    existing = set(inspector.get_table_names())
    missing = set(Base.metadata.tables) - existing
    if missing:
        logging.warning("Creating missing database tables: %s", sorted(missing))
        Base.metadata.create_all(bind=engine)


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
