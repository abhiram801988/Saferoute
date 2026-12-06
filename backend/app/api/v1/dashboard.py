from typing import Annotated

from fastapi import APIRouter, Depends, Request

from app.core.deps import DbSession, require_roles
from app.core.responses import ERROR_RESPONSES, SuccessResponse, ok
from app.models import RoleName, User
from app.schemas.dashboard import DashboardSummary
from app.services import dashboard_service

router = APIRouter(prefix="/dashboard", tags=["Dashboard"])

AdminUser = Annotated[User, Depends(require_roles(RoleName.SCHOOL_ADMIN, RoleName.TRANSPORT_MANAGER))]


@router.get("/summary", response_model=SuccessResponse[DashboardSummary], responses=ERROR_RESPONSES,
            summary="Summary cards for the caller's school")
def summary(request: Request, db: DbSession, user: AdminUser) -> dict:
    return ok(request, dashboard_service.get_summary(db, user))
