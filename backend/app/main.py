"""FastAPI application factory."""

from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.routing import APIRoute

from app.api import oauth, realtime
from app.api.errors import install_error_handlers
from app.api.router import api_router
from app.auth.service import SESSION_COOKIE, user_for_session
from app.config import get_settings
from app.db import dispose_engine
from app.jobs import background_jobs
from app.mcp_server.server import install as install_mcp
from app.realtime.bus import LocalBus, PgBus
from app.realtime.hub import Hub, set_hub
from app.services.context import add_event_listener, remove_event_listener


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings = get_settings()
    bus = PgBus(settings.database_url) if settings.realtime_bus == "postgres" else LocalBus()
    hub = Hub(bus)
    set_hub(hub)
    await hub.start()
    add_event_listener(hub.publish_event)
    try:
        async with (
            app.state.mcp.session_manager.run(),
            background_jobs(enabled=settings.run_background_jobs),
        ):
            yield
    finally:
        remove_event_listener(hub.publish_event)
        await hub.stop()
        set_hub(None)
        await dispose_engine()


def _operation_id(route: APIRoute) -> str:
    # Clean names for the generated TypeScript client (e.g. listConversations).
    return route.name


async def _ws_user(websocket, session):
    return await user_for_session(session, websocket.cookies.get(SESSION_COOKIE))


def create_app() -> FastAPI:
    app = FastAPI(
        title="DibsInbox",
        version="0.1.0",
        lifespan=lifespan,
        docs_url="/api/docs",
        openapi_url="/api/openapi.json",
        generate_unique_id_function=_operation_id,
    )
    install_error_handlers(app)
    app.include_router(api_router)
    app.include_router(realtime.router)
    app.include_router(oauth.root_router)
    install_mcp(app)
    app.state.resolve_ws_user = _ws_user
    return app


app = create_app()
