"""In-process background jobs (no separate worker yet)."""

import asyncio
import contextlib
import logging

from app.db import get_sessionmaker
from app.services.conversations import wake_snoozed

log = logging.getLogger(__name__)


async def _snooze_loop(interval: float) -> None:
    while True:
        try:
            async with get_sessionmaker()() as session:
                woke = await wake_snoozed(session)
                if woke:
                    log.info("woke %d snoozed conversation(s)", woke)
        except Exception:  # noqa: BLE001 - keep the loop alive
            log.exception("snooze job failed")
        await asyncio.sleep(interval)


@contextlib.asynccontextmanager
async def background_jobs(enabled: bool, interval: float = 30.0):
    tasks = [asyncio.create_task(_snooze_loop(interval))] if enabled else []
    try:
        yield
    finally:
        for t in tasks:
            t.cancel()
        for t in tasks:
            with contextlib.suppress(asyncio.CancelledError):
                await t
