"""WebSocket fan-out, presence and collision detection (two people replying at once).

Every API process has one ``Hub``. Domain events and presence updates are published on the
bus; every hub receives them and pushes to its own sockets. Presence is ephemeral (memory
only), refreshed by client heartbeats and expired after ``PRESENCE_TTL`` seconds.
"""

import asyncio
import contextlib
import logging
import time
import uuid
from dataclasses import dataclass, field
from typing import Literal

from fastapi import WebSocket

from app.realtime.bus import Bus, LocalBus

log = logging.getLogger(__name__)

PRESENCE_TTL = 45.0
PresenceState = Literal["viewing", "replying"]


@dataclass(eq=False)
class Connection:
    websocket: WebSocket
    workspace_id: uuid.UUID
    user_id: uuid.UUID
    user_name: str
    id: str = field(default_factory=lambda: uuid.uuid4().hex)
    # conversation_id -> state, for this connection
    presence: dict[str, PresenceState] = field(default_factory=dict)

    async def send(self, message: dict) -> None:
        await self.websocket.send_json(message)


@dataclass
class PresenceEntry:
    user_id: str
    name: str
    state: PresenceState
    expires: float


class Hub:
    def __init__(self, bus: Bus | None = None):
        self.bus: Bus = bus or LocalBus()
        self.connections: dict[str, set[Connection]] = {}
        # workspace -> conversation -> "user:connection" -> entry
        self.presence: dict[str, dict[str, dict[str, PresenceEntry]]] = {}
        self._sweeper: asyncio.Task | None = None

    # ------------------------------------------------------------------ lifecycle

    async def start(self, sweep_interval: float = 10.0) -> None:
        await self.bus.start(self.on_bus_message)
        self._sweeper = asyncio.create_task(self._sweep_loop(sweep_interval))

    async def stop(self) -> None:
        if self._sweeper:
            self._sweeper.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await self._sweeper
        await self.bus.stop()

    async def connect(self, conn: Connection) -> None:
        self.connections.setdefault(str(conn.workspace_id), set()).add(conn)

    async def disconnect(self, conn: Connection) -> None:
        self.connections.get(str(conn.workspace_id), set()).discard(conn)
        for conversation_id in list(conn.presence):
            await self.set_presence(conn, conversation_id, None)

    # ------------------------------------------------------------------ publishing

    async def publish_event(self, workspace_id: uuid.UUID, event: dict) -> None:
        """Service-layer listener: called after commit for every emitted event."""
        await self.bus.publish({"kind": "event", "workspace_id": str(workspace_id), "event": event})

    async def set_presence(
        self, conn: Connection, conversation_id: str, state: PresenceState | None
    ) -> None:
        """Record what this connection is doing on a conversation (None = left)."""
        if state is None:
            conn.presence.pop(conversation_id, None)
        else:
            # A socket shows presence on one conversation at a time.
            for other in [c for c in conn.presence if c != conversation_id]:
                await self.set_presence(conn, other, None)
            conn.presence[conversation_id] = state
        await self.bus.publish(
            {
                "kind": "presence",
                "workspace_id": str(conn.workspace_id),
                "conversation_id": conversation_id,
                "key": f"{conn.user_id}:{conn.id}",
                "user_id": str(conn.user_id),
                "name": conn.user_name,
                "state": state,
                "expires": time.time() + PRESENCE_TTL,
            }
        )

    async def heartbeat(self, conn: Connection) -> None:
        for conversation_id, state in list(conn.presence.items()):
            await self.set_presence(conn, conversation_id, state)

    # ------------------------------------------------------------------ receiving

    async def on_bus_message(self, message: dict) -> None:
        ws_id = message.get("workspace_id")
        if message.get("kind") == "event":
            await self._broadcast(ws_id, message["event"])
        elif message.get("kind") == "presence":
            convs = self.presence.setdefault(ws_id, {})
            entries = convs.setdefault(message["conversation_id"], {})
            if message["state"] is None:
                entries.pop(message["key"], None)
            else:
                entries[message["key"]] = PresenceEntry(
                    user_id=message["user_id"],
                    name=message["name"],
                    state=message["state"],
                    expires=message["expires"],
                )
            await self._broadcast(ws_id, self.snapshot(ws_id, message["conversation_id"]))

    def snapshot(self, workspace_id: str, conversation_id: str) -> dict:
        """Who is on a conversation, merged per user (replying beats viewing)."""
        now = time.time()
        entries = self.presence.get(workspace_id, {}).get(conversation_id, {})
        users: dict[str, dict] = {}
        for e in entries.values():
            if e.expires < now:
                continue
            u = users.setdefault(
                e.user_id, {"user_id": e.user_id, "name": e.name, "state": e.state}
            )
            if e.state == "replying":
                u["state"] = "replying"
        replying = [u for u in users.values() if u["state"] == "replying"]
        return {
            "type": "presence",
            "conversation_id": conversation_id,
            "users": sorted(users.values(), key=lambda u: u["name"]),
            "collision": len(replying) >= 2,
        }

    async def _broadcast(self, workspace_id: str, message: dict) -> None:
        for conn in list(self.connections.get(workspace_id, ())):
            try:
                await conn.send(message)
            except Exception:  # noqa: BLE001 - a dead socket must not break the others
                self.connections.get(workspace_id, set()).discard(conn)

    async def sweep(self) -> None:
        """Drop expired presence (e.g. a process died without sending 'left')."""
        now = time.time()
        for ws_id, convs in self.presence.items():
            for conv_id, entries in list(convs.items()):
                expired = [k for k, e in entries.items() if e.expires < now]
                for k in expired:
                    del entries[k]
                if expired:
                    await self._broadcast(ws_id, self.snapshot(ws_id, conv_id))
                if not entries:
                    del convs[conv_id]

    async def _sweep_loop(self, interval: float) -> None:
        while True:
            await asyncio.sleep(interval)
            try:
                await self.sweep()
            except Exception:  # noqa: BLE001
                log.exception("presence sweep failed")


_hub: Hub | None = None


def get_hub() -> Hub:
    global _hub
    if _hub is None:
        _hub = Hub()
    return _hub


def set_hub(hub: Hub | None) -> None:
    global _hub
    _hub = hub
