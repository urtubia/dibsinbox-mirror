import os

# Tests always use a dedicated database (never DATABASE_URL, which may point at dev data).
os.environ["DATABASE_URL"] = os.environ.get(
    "TEST_DATABASE_URL", "postgresql+asyncpg://dibs:dibs@localhost:5433/dibsinbox_test"
)
os.environ["APP_ENV"] = "test"
os.environ["RUN_BACKGROUND_JOBS"] = "false"

import pytest  # noqa: E402
from alembic.config import Config  # noqa: E402
from httpx import ASGITransport, AsyncClient  # noqa: E402
from sqlalchemy import text  # noqa: E402
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine  # noqa: E402

from alembic import command  # noqa: E402
from app.config import get_settings  # noqa: E402
from app.db import get_session  # noqa: E402
from app.email.fake import FakeProvider  # noqa: E402
from app.email.provider import set_provider  # noqa: E402
from app.main import create_app  # noqa: E402
from app.storage import MemoryStorage, set_storage  # noqa: E402

BACKEND_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


@pytest.fixture(scope="session")
async def engine():
    """Fresh schema per test session, built by running the real migrations."""
    url = get_settings().database_url
    eng = create_async_engine(url)
    async with eng.begin() as conn:
        await conn.execute(text("DROP SCHEMA public CASCADE"))
        await conn.execute(text("CREATE SCHEMA public"))

    cfg = Config(os.path.join(BACKEND_DIR, "alembic.ini"))
    cfg.set_main_option("script_location", os.path.join(BACKEND_DIR, "alembic"))
    cfg.attributes["configure_logger"] = False
    async with eng.begin() as conn:

        def _upgrade(sync_conn):
            cfg.attributes["connection"] = sync_conn
            command.upgrade(cfg, "head")

        await conn.run_sync(_upgrade)
    yield eng
    await eng.dispose()


@pytest.fixture
async def db(engine):
    """A session wrapped in an outer transaction that is rolled back after each test.

    Code under test may call ``commit()`` freely: commits become savepoint releases.
    """
    async with engine.connect() as conn:
        trans = await conn.begin()
        session = AsyncSession(
            bind=conn, expire_on_commit=False, join_transaction_mode="create_savepoint"
        )
        try:
            yield session
        finally:
            await session.close()
            await trans.rollback()


@pytest.fixture
def app(db):
    application = create_app()

    async def _session_override():
        yield db

    application.dependency_overrides[get_session] = _session_override
    return application


@pytest.fixture
async def client(app):
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
        yield c


@pytest.fixture(autouse=True)
def memory_storage():
    storage = MemoryStorage()
    set_storage(storage)
    yield storage
    set_storage(None)


@pytest.fixture(autouse=True)
def outbox():
    provider = FakeProvider()
    set_provider(provider)
    yield provider
    set_provider(None)
