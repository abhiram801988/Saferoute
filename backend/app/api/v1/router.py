from fastapi import APIRouter

from app.api.v1 import auth, dashboard, devices, health, iot, management, parent, student_profiles

api_router = APIRouter(prefix="/api/v1")
api_router.include_router(health.router)
api_router.include_router(auth.router)
api_router.include_router(dashboard.router)
api_router.include_router(iot.router)
api_router.include_router(student_profiles.router)
api_router.include_router(management.router)
api_router.include_router(devices.router)
api_router.include_router(parent.router)
