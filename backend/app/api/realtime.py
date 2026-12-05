"""WebSocket endpoint: ``/api/w/{workspace_id}/realtime``.

Client -> server:
  {"type": "presence", "conversation_id": "...", "state": "viewing" | "replying" | null}
  {"type": "ping"}                      (heartbeat; also refreshes presence, send every ~15 s)
Server -> client:
  {"type": "ready"}
  domain events, e.g. {"type": "conversation.updated", "conversation_id": "..."}
  {"type": "presence", "conversation_id": "...", "users": [...], "collision": bool}
  {"type": "pong"}
"""

import uuid

from fastapi import APIRouter, WebSocket, WebSocketDisconnect, status
from sqlalchemy import func, select

from app.config import get_settings
from app.db import get_session
from app.models import Membership, User
from app.realtime.hub import Connection, get_hub

router = APIRouter()


async def _authenticate(websocket: WebSocket, workspace_id: uuid.UUID) -> User | None:
    session_gen = websocket.app.dependency_overrides.get(get_session, get_session)()
    session = await anext(session_gen)
    try:
        user = getattr(websocket.state, "user", None)
        resolver = getattr(websocket.app.state, "resolve_ws_user", None)
        if user is None and resolver is not None:
            user = await resolver(websocket, session)
        dev_email = websocket.query_params.get("dev_user")
        if user is None and dev_email and get_settings().is_dev:
            user = await session.scalar(
                select(User).where(func.lower(User.email) == dev_email.lower())
            )
        if user is None:
            return None
        if await session.get(Membership, (user.id, workspace_id)) is None:
            return None
        return user
    finally:
        await session_gen.aclose()


@router.websocket("/api/w/{workspace_id}/realtime")
async def realtime(websocket: WebSocket, workspace_id: uuid.UUID):
    user = await _authenticate(websocket, workspace_id)
    if user is None:
        await websocket.close(code=status.WS_1008_POLICY_VIOLATION)
        return
    await websocket.accept()
    hub = get_hub()
    conn = Connection(
        websocket=websocket,
        workspace_id=workspace_id,
        user_id=user.id,
        user_name=user.name or user.email,
    )
    await hub.connect(conn)
    await conn.send({"type": "ready"})
    try:
        while True:
            msg = await websocket.receive_json()
            kind = msg.get("type")
            if kind == "ping":
                await hub.heartbeat(conn)
                await conn.send({"type": "pong"})
            elif kind == "presence":
                conversation_id = str(msg.get("conversation_id") or "")
                state = msg.get("state")
                if not conversation_id or state not in ("viewing", "replying", None):
                    await conn.send({"type": "error", "message": "bad presence message"})
                    continue
                await hub.set_presence(conn, conversation_id, state)
    except WebSocketDisconnect:
        pass
    finally:
        await hub.disconnect(conn)
