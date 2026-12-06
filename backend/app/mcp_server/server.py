"""MCP server at ``/mcp`` (Streamable HTTP), acting as an OAuth 2.1 resource server.

Each HTTP request is authenticated with a bearer token from our own authorization server
(:mod:`app.oauth`). The token resolves to one user in one workspace; tools then call the same
service layer as the REST API with an ``Actor(kind=agent)`` carrying the granted scopes.

Stateless + JSON responses: no MCP session affinity, so any API process can serve any request.
"""

import contextvars
import functools
import json
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Any

from fastapi import FastAPI
from fastapi.responses import JSONResponse
from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.server.streamable_http_manager import StreamableHTTPASGIApp
from mcp.server.transport_security import TransportSecuritySettings
from mcp.types import Icon
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.routing import Route
from starlette.types import Receive, Scope, Send

from app.config import get_settings
from app.db import get_session
from app.oauth import service as oauth
from app.services.context import Ctx
from app.services.errors import DomainError

INSTRUCTIONS = """\
Shared team inbox. Conversations are referenced by their number (e.g. 42). Typical flow: \
list_conversations (mine or unassigned) → get_conversation → assign_to_me → draft_reply or \
add_note → set_status. Replies are saved as drafts for a teammate to review unless the \
workspace allows sending from connected apps (send_reply).\
"""


@dataclass
class RequestState:
    session: AsyncSession
    token: oauth.TokenInfo


_current: contextvars.ContextVar[RequestState | None] = contextvars.ContextVar(
    "mcp_request", default=None
)


def current() -> RequestState:
    state = _current.get()
    if state is None:  # pragma: no cover - the auth wrapper always sets it
        raise ToolError("Not authenticated")
    return state


def ctx() -> Ctx:
    """Service context for the current tool call."""
    state = current()
    return Ctx(session=state.session, actor=oauth.actor_for(state.token))


def tool_errors[**P, R](fn: Callable[P, Awaitable[R]]) -> Callable[P, Awaitable[R]]:
    """Turn domain errors into clean tool errors the model can read and act on."""

    @functools.wraps(fn)
    async def wrapper(*args: P.args, **kwargs: P.kwargs) -> R:
        try:
            return await fn(*args, **kwargs)
        except DomainError as exc:
            await current().session.rollback()
            raise ToolError(exc.message) from exc

    return wrapper


# ------------------------------------------------------------------ resource metadata


def protected_resource_metadata() -> dict:
    """RFC 9728: ``resource`` must equal the MCP URL exactly; our AS is listed first."""
    return {
        "resource": oauth.mcp_resource(),
        "authorization_servers": [oauth.issuer()],
        "scopes_supported": list(oauth.SCOPES),
        "bearer_methods_supported": ["header"],
        "resource_name": "Team inbox",
    }


def resource_metadata_url() -> str:
    return f"{oauth.issuer()}/.well-known/oauth-protected-resource/mcp"


# ------------------------------------------------------------------ auth wrapper


class BearerAuthApp:
    """ASGI wrapper: resolve the bearer token, then hand the request to the MCP transport."""

    def __init__(self, inner: StreamableHTTPASGIApp):
        self.inner = inner

    async def _reject(self, scope: Scope, receive: Receive, send: Send, error: str, desc: str):
        challenge = f'Bearer resource_metadata="{resource_metadata_url()}"'
        if error != "invalid_request":
            challenge += f', error="{error}", error_description="{desc}"'
        response = JSONResponse(
            {"error": error, "error_description": desc},
            status_code=401,
            headers={"WWW-Authenticate": challenge},
        )
        await response(scope, receive, send)

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        headers = dict(scope.get("headers") or [])
        auth = headers.get(b"authorization", b"").decode()
        if not auth.lower().startswith("bearer "):
            return await self._reject(scope, receive, send, "invalid_request", "Missing token")

        app: FastAPI = scope["app"]
        get = app.dependency_overrides.get(get_session, get_session)  # tests share their session
        sessions = get()
        session = await anext(sessions)
        try:
            info = await oauth.resolve_access_token(session, auth[7:].strip())
            if info is None:
                return await self._reject(
                    scope, receive, send, "invalid_token", "Token is invalid or expired"
                )
            await session.commit()
            reset = _current.set(RequestState(session=session, token=info))
            try:
                await self.inner(scope, receive, send)
            finally:
                _current.reset(reset)
        finally:
            await sessions.aclose()


# ------------------------------------------------------------------ assembly


def build_server() -> MCPServer:
    from app.mcp_server import tools

    web = get_settings().web_url.rstrip("/")
    server = MCPServer(
        name="team-inbox",
        title="DibsInbox",
        instructions=INSTRUCTIONS,
        version="0.1.0",
        website_url=web,
        # Shown by MCP clients next to the connector (docs/brand/).
        icons=[
            Icon(src=f"{web}/icon-512.png", mime_type="image/png", sizes=["512x512"]),
            Icon(src=f"{web}/icon-192.png", mime_type="image/png", sizes=["192x192"]),
            Icon(src=f"{web}/favicon.svg", mime_type="image/svg+xml", sizes=["any"]),
        ],
    )
    tools.register(server)
    return server


def install(app: FastAPI) -> MCPServer:
    """Mount ``/mcp`` and the protected-resource metadata on the FastAPI app.

    The caller must run ``server.session_manager.run()`` for the app's lifetime.
    """
    server = build_server()
    server.streamable_http_app(
        stateless_http=True,
        json_response=True,
        # Bearer tokens (not cookies) authenticate every request, and we sit behind a proxy
        # with our own Host header, so the SDK's DNS-rebinding guard isn't needed here.
        transport_security=TransportSecuritySettings(enable_dns_rebinding_protection=False),
    )
    endpoint = BearerAuthApp(StreamableHTTPASGIApp(server.session_manager))
    app.router.routes.append(Route("/mcp", endpoint=endpoint, methods=["GET", "POST", "DELETE"]))

    async def metadata(_request):
        return JSONResponse(protected_resource_metadata())

    for path in (
        "/.well-known/oauth-protected-resource/mcp",
        "/.well-known/oauth-protected-resource",
    ):
        app.router.routes.append(Route(path, endpoint=metadata, methods=["GET"]))
    app.state.mcp = server
    return server


def to_json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, default=str)
