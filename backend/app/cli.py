"""Operational commands: ``python -m app.cli <command>``.

replay-inbound [--event ID]           re-process unprocessed/failed inbound events
send-sample --to ADDR [--subject S]   inject a sample inbound email (dev)
seed-demo [--reset]                   create the fictional "Brightside Bikes" demo workspace (dev)
"""

import argparse
import asyncio
import uuid

from app.db import dispose_engine, get_sessionmaker
from app.email.local import LocalProvider
from app.email.provider import get_provider
from app.email.samples import sample_raw_email
from app.services import inbound


async def replay(event: str | None) -> None:
    provider = get_provider()
    async with get_sessionmaker()() as session:
        if event:
            ids = [uuid.UUID(event)]
            await inbound.reset_event(session, ids[0])
            await session.commit()
        else:
            ids = await inbound.pending_event_ids(session, include_failed=True)
        ok = failed = 0
        for event_id in ids:
            result = await inbound.process_event(session, event_id, provider)
            if result is None:
                failed += 1
            else:
                ok += 1
        print(f"replayed {len(ids)} event(s): {ok} ok, {failed} failed/skipped")


async def send_sample(to: str, subject: str, text: str) -> None:
    provider = LocalProvider()
    raw = sample_raw_email(to=to, subject=subject, text=text)
    payload = {"raw": raw, "recipients": [to]}
    async with get_sessionmaker()() as session:
        event_id, _ = await inbound.store_event(
            session, provider.name, provider.dedupe_key(payload), payload
        )
        await session.commit()
        result = await inbound.process_event(session, event_id, provider)
        if result:
            print(f"conversation #{result.conversation.number} ({result.conversation.id})")
        else:
            print(f"event {event_id} failed; see inbound_events.error")


async def seed_demo(reset: bool) -> None:
    from app.config import get_settings
    from app.demo import OWNER_EMAIL, DemoExists, seed
    from app.demo import reset as reset_demo

    if not get_settings().is_dev:
        raise SystemExit("seed-demo only runs in development")
    async with get_sessionmaker()() as session:
        if reset and await reset_demo(session):
            print("deleted the previous demo workspace")
        try:
            ws = await seed(session)
        except DemoExists as exc:
            raise SystemExit(f"{exc}; nothing to do") from None
    print(f"demo workspace ready: {ws.name} ({ws.id}); sign in as {OWNER_EMAIL}")


def main() -> None:
    parser = argparse.ArgumentParser(prog="python -m app.cli")
    sub = parser.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("replay-inbound", help="re-process unprocessed/failed inbound events")
    r.add_argument("--event", help="re-process this event id even if already processed")
    s = sub.add_parser("send-sample", help="inject a sample inbound email")
    s.add_argument("--to", required=True)
    s.add_argument("--subject", default="Help with my order")
    s.add_argument("--text", default="Hi! My order #1234 hasn't arrived yet. Can you help?")
    d = sub.add_parser("seed-demo", help="create the demo workspace (dev only)")
    d.add_argument("--reset", action="store_true", help="delete and recreate it")
    args = parser.parse_args()

    async def run():
        try:
            if args.cmd == "replay-inbound":
                await replay(args.event)
            elif args.cmd == "seed-demo":
                await seed_demo(args.reset)
            else:
                await send_sample(args.to, args.subject, args.text)
        finally:
            await dispose_engine()

    asyncio.run(run())


if __name__ == "__main__":
    main()
