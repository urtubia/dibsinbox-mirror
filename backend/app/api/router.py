from fastapi import APIRouter

from app.api import (
    activity,
    assignment,
    attachments,
    auth,
    conversations,
    health,
    inbound,
    messages,
    oauth,
    saved_replies,
    search,
    tags,
    workspaces,
)

api_router = APIRouter(prefix="/api")
api_router.include_router(health.router)
api_router.include_router(activity.router)
api_router.include_router(inbound.router)
api_router.include_router(attachments.router)
api_router.include_router(workspaces.router)
api_router.include_router(conversations.router)
api_router.include_router(assignment.router)
api_router.include_router(messages.router)
api_router.include_router(tags.router)
api_router.include_router(saved_replies.router)
api_router.include_router(search.router)
api_router.include_router(auth.router)
api_router.include_router(oauth.router)
