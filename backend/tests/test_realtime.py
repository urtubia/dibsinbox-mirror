import asyncio
import json
import time

import pytest
from httpx import AsyncClient
from httpx_ws import WebSocketDisconnect, aconnect_ws
from httpx_ws.transport import ASGIWebSocketTransport

from app.config import get_settings
from app.realtime.bus import PgBus
from app.realtime.hub import Hub, set_hub
from app.services import assignment
from app.services.context import add_event_listener, remove_event_listener
from tests.factories import (
    add_member,
    ctx_for,
    deliver_email,
    make_mailbox,
    make_user,
    make_workspace,
)


@pytest.fixture
async def hub():
    h = Hub()  # LocalBus
    set_hub(h)
    await h.start(sweep_interval=3600)
    add_event_listener(h.publish_event)
    yield h
    remove_event_listener(h.publish_event)
    await h.stop()
    set_hub(None)


@pytest.fixture
async def world(db):
    maya = await make_user(db, "maya@acme.test", "Maya")
    sam = await make_user(db, "sam@acme.test", "Sam")
    ws = await make_workspace(db, slug="acme", owner=maya)
    await add_member(db, ws, sam)
    mb = await make_mailbox(db, ws)
    conv = (await deliver_email(db, mb)).conversation
    return dict(maya=maya, sam=sam, ws=ws, conv=conv)


def ws_client(app):
    # Opened inside each test: the transport's task group must exit in the task that entered it.
    return AsyncClient(transport=ASGIWebSocketTransport(app), base_url="http://test")


async def recv_until(ws, predicate):
    async with asyncio.timeout(2):
        while True:
            msg = await ws.receive_json()
            if predicate(msg):
                return msg


async def test_rejects_non_members(app, world, hub, db):
    await make_user(db, "x@else.test")
    url = f"/api/w/{world['ws'].id}/realtime?dev_user=x@else.test"
    async with ws_client(app) as client:
        with pytest.raises(WebSocketDisconnect) as exc:
            async with aconnect_ws(url, client) as ws:
                await ws.receive_json()
    assert exc.value.code == 1008


async def test_events_are_pushed_after_commit(app, world, hub, db):
    url = f"/api/w/{world['ws'].id}/realtime?dev_user=maya@acme.test"
    async with ws_client(app) as client, aconnect_ws(url, client) as ws:
        assert (await ws.receive_json())["type"] == "ready"
        ctx = ctx_for(db, world["ws"], world["sam"])
        await assignment.assign_to_me(ctx, world["conv"].id)
        await ctx.commit()
        msg = await recv_until(ws, lambda m: m["type"] == "conversation.assigned")
        assert msg["conversation_id"] == str(world["conv"].id)
        assert msg["assignee_id"] == str(world["sam"].id)


async def test_presence_and_collision(app, world, hub):
    base = f"/api/w/{world['ws'].id}/realtime?dev_user="
    conv = str(world["conv"].id)
    async with (
        ws_client(app) as client,
        aconnect_ws(base + "maya@acme.test", client) as maya,
        aconnect_ws(base + "sam@acme.test", client) as sam,
    ):
        await maya.receive_json()
        await sam.receive_json()
        await maya.send_json({"type": "presence", "conversation_id": conv, "state": "viewing"})
        snap = await recv_until(sam, lambda m: m["type"] == "presence")
        assert [(u["name"], u["state"]) for u in snap["users"]] == [("Maya", "viewing")]
        assert snap["collision"] is False

        await maya.send_json({"type": "presence", "conversation_id": conv, "state": "replying"})
        await sam.send_json({"type": "presence", "conversation_id": conv, "state": "replying"})
        snap = await recv_until(maya, lambda m: m["type"] == "presence" and m["collision"])
        assert {u["name"] for u in snap["users"]} == {"Maya", "Sam"}

        await sam.send_json({"type": "ping"})
        await recv_until(sam, lambda m: m["type"] == "pong")

    # Both disconnected -> presence cleared.
    assert hub.snapshot(str(world["ws"].id), conv)["users"] == []


async def test_presence_expires(hub, world):
    ws_id, conv = str(world["ws"].id), "c1"
    await hub.on_bus_message(
        {
            "kind": "presence",
            "workspace_id": ws_id,
            "conversation_id": conv,
            "key": "u:1",
            "user_id": "u",
            "name": "Ghost",
            "state": "viewing",
            "expires": time.time() - 1,
        }
    )
    assert hub.snapshot(ws_id, conv)["users"] == []
    await hub.sweep()
    assert conv not in hub.presence.get(ws_id, {})


async def test_pg_bus_roundtrip():
    """LISTEN/NOTIFY delivers to a second bus (i.e. another API process)."""
    url = get_settings().database_url
    a, b = PgBus(url), PgBus(url)
    received = asyncio.Queue()

    async def noop(_):
        return None

    await a.start(noop)
    await b.start(received.put)
    try:
        await a.publish({"kind": "event", "workspace_id": "w", "event": {"type": "x"}})
        msg = await asyncio.wait_for(received.get(), timeout=3)
        assert msg == {"kind": "event", "workspace_id": "w", "event": {"type": "x"}}
        assert json.dumps(msg)
    finally:
        await a.stop()
        await b.stop()


async def test_websocket_authenticates_with_session_cookie(app, db, hub, outbox):
    import re

    maya = await make_user(db, "cookie@example.com", "Cookie")
    ws = await make_workspace(db, owner=maya)
    async with ws_client(app) as client:
        await client.post("/api/auth/magic-link", json={"email": "cookie@example.com"})
        token = re.search(r"token=([\w-]+)", outbox.sent[-1].text).group(1)
        await client.post("/api/auth/magic-link/verify", json={"token": token})
        async with aconnect_ws(f"/api/w/{ws.id}/realtime", client) as sock:
            assert (await sock.receive_json())["type"] == "ready"
