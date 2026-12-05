from fastapi import APIRouter

from app.api import activity, health

api_router = APIRouter(prefix="/api")
api_router.include_router(health.router)
api_router.include_router(activity.router)
