from fastapi import APIRouter

from app.api import activity, attachments, health, inbound, workspaces

api_router = APIRouter(prefix="/api")
api_router.include_router(health.router)
api_router.include_router(activity.router)
api_router.include_router(inbound.router)
api_router.include_router(attachments.router)
api_router.include_router(workspaces.router)
