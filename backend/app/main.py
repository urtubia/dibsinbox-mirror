"""FastAPI application factory."""

from contextlib import asynccontextmanager

from fastapi import FastAPI

from app.api.errors import install_error_handlers
from app.api.router import api_router
from app.config import get_settings
from app.db import dispose_engine
from app.jobs import background_jobs


@asynccontextmanager
async def lifespan(app: FastAPI):
    async with background_jobs(enabled=get_settings().run_background_jobs):
        yield
    await dispose_engine()


def create_app() -> FastAPI:
    app = FastAPI(
        title="DibsInbox",
        version="0.1.0",
        lifespan=lifespan,
        docs_url="/api/docs",
        openapi_url="/api/openapi.json",
    )
    install_error_handlers(app)
    app.include_router(api_router)
    return app


app = create_app()
