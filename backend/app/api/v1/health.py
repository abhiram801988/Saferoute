from fastapi import APIRouter, Request
from sqlalchemy import text

from app import __version__
from app.config import get_settings
from app.core.deps import DbSession
from app.core.responses import SuccessResponse, ok
from app.schemas.health import HealthStatus

router = APIRouter(tags=["System"])


@router.get("/health", response_model=SuccessResponse[HealthStatus], summary="Service and database health")
def health(request: Request, db: DbSession) -> dict:
    settings = get_settings()
    try:
        db.execute(text("SELECT 1"))
        database = "up"
    except Exception:  # noqa: BLE001 - health must report, not raise
        database = "down"
    data = {
        "status": "ok" if database == "up" else "degraded",
        "version": __version__,
        "environment": settings.app_env.value,
        "database": database,
        "simulator_enabled": settings.simulator_enabled,
    }
    return ok(request, data)
