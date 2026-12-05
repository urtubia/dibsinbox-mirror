"""Message bus between API processes.

``PgBus`` uses Postgres LISTEN/NOTIFY (no Redis). ``LocalBus`` delivers in-process (tests,
single process).
"""

import asyncio
import json
import logging
from collections.abc import Awaitable, Callable
from typing import Protocol

log = logging.getLogger(__name__)

CHANNEL = "dibs_realtime"
Handler = Callable[[dict], Awaitable[None]]


class Bus(Protocol):
    async def start(self, handler: Handler) -> None: ...

    async def publish(self, message: dict) -> None: ...

    async def stop(self) -> None: ...


class LocalBus:
    def __init__(self):
        self.handler: Handler | None = None

    async def start(self, handler: Handler) -> None:
        self.handler = handler

    async def publish(self, message: dict) -> None:
        if self.handler is not None:
            await self.handler(json.loads(json.dumps(message, default=str)))

    async def stop(self) -> None:
        self.handler = None


class PgBus:
    """NOTIFY payloads are limited to 8000 bytes; our messages are small ids/state."""

    def __init__(self, dsn: str):
        # SQLAlchemy URL -> plain asyncpg DSN
        self.dsn = dsn.replace("postgresql+asyncpg://", "postgresql://")
        self.listen_conn = None
        self.publish_conn = None
        self.handler: Handler | None = None
        self._lock = asyncio.Lock()

    async def start(self, handler: Handler) -> None:
        import asyncpg

        self.handler = handler
        self.listen_conn = await asyncpg.connect(self.dsn)
        self.publish_conn = await asyncpg.connect(self.dsn)
        await self.listen_conn.add_listener(CHANNEL, self._on_notify)

    def _on_notify(self, _conn, _pid, _channel, payload: str) -> None:
        if self.handler is None:
            return
        try:
            message = json.loads(payload)
        except ValueError:
            log.warning("bad realtime payload")
            return
        task = asyncio.get_running_loop().create_task(self.handler(message))
        task.add_done_callback(_log_task_error)

    async def publish(self, message: dict) -> None:
        payload = json.dumps(message, default=str)
        if len(payload.encode()) > 7900:
            log.warning("realtime payload too large, dropped: %s", message.get("type"))
            return
        async with self._lock:
            if self.publish_conn is None or self.publish_conn.is_closed():
                import asyncpg

                self.publish_conn = await asyncpg.connect(self.dsn)
            await self.publish_conn.execute("SELECT pg_notify($1, $2)", CHANNEL, payload)

    async def stop(self) -> None:
        for conn in (self.listen_conn, self.publish_conn):
            if conn is not None and not conn.is_closed():
                await conn.close()
        self.handler = None


def _log_task_error(task: asyncio.Task) -> None:
    if not task.cancelled() and task.exception() is not None:
        log.error("realtime handler failed", exc_info=task.exception())
