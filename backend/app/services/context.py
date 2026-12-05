"""Who is acting, in which workspace — passed to every service call.

One service layer, two front doors: REST builds a ``Ctx`` from the session cookie, MCP builds
one from the OAuth access token. Services never look at HTTP details.
"""

import uuid
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from typing import Any, TypeVar

from sqlalchemy.ext.asyncio import AsyncSession

from app.models import ActorKind, Base, Role, Via
from app.services.errors import Forbidden, NotFound

ROLE_RANK = {Role.member: 0, Role.admin: 1, Role.owner: 2}

ALL_SCOPES = frozenset({"inbox:read", "inbox:write", "inbox:send"})


@dataclass(frozen=True)
class Actor:
    user_id: uuid.UUID | None
    workspace_id: uuid.UUID
    kind: ActorKind = ActorKind.user
    role: Role = Role.member
    oauth_client_id: str | None = None
    # Web users have every scope; MCP tokens carry what was granted.
    scopes: frozenset[str] = ALL_SCOPES

    @property
    def via(self) -> Via:
        return {ActorKind.user: Via.web, ActorKind.agent: Via.mcp}.get(self.kind, Via.system)


Event = dict[str, Any]
EventListener = Callable[[uuid.UUID, Event], Awaitable[None]]
_listeners: list[EventListener] = []


def add_event_listener(listener: EventListener) -> None:
    """Register a callback that receives events after a successful commit (e.g. realtime)."""
    _listeners.append(listener)


def remove_event_listener(listener: EventListener) -> None:
    if listener in _listeners:
        _listeners.remove(listener)


def clear_event_listeners() -> None:
    _listeners.clear()


M = TypeVar("M", bound=Base)


@dataclass
class Ctx:
    session: AsyncSession
    actor: Actor
    events: list[Event] = field(default_factory=list)
    _after_commit: list[Callable[[], Awaitable[None]]] = field(default_factory=list)

    @property
    def workspace_id(self) -> uuid.UUID:
        return self.actor.workspace_id

    # ---- authorization helpers ----
    def require_role(self, role: Role) -> None:
        # Admin actions (settings, mailboxes, members, sending policy) are for people only;
        # connected apps act with a member's rights at most.
        if ROLE_RANK[role] > ROLE_RANK[Role.member] and self.actor.kind == ActorKind.agent:
            raise Forbidden("Connected apps can't change workspace settings")
        if ROLE_RANK[self.actor.role] < ROLE_RANK[role]:
            raise Forbidden(f"Requires {role.value} role")

    def require_scope(self, scope: str) -> None:
        if scope not in self.actor.scopes:
            raise Forbidden(f"Requires the {scope} scope", scope=scope)

    async def require_send(self) -> None:
        """Sending needs ``inbox:send``; connected apps also need the workspace to allow it.

        Checked live, so an admin turning sending off takes effect on existing tokens at once.
        """
        self.require_scope("inbox:send")
        if self.actor.kind == ActorKind.agent:
            from app.models import Workspace

            ws = await self.session.get(Workspace, self.workspace_id)
            if ws is None or not ws.mcp_send_enabled:
                raise Forbidden(
                    "Sending from connected apps is turned off for this workspace; "
                    "save a draft for a teammate to review instead",
                    scope="inbox:send",
                )

    # ---- workspace scoping ----
    async def get(self, model: type[M], id_: uuid.UUID, *, what: str | None = None) -> M:
        """Load a tenant-owned row by id; anything outside this workspace is 'not found'."""
        obj = await self.session.get(model, id_)
        if obj is None or getattr(obj, "workspace_id", None) != self.workspace_id:
            raise NotFound(f"{what or model.__name__} not found")
        return obj

    # ---- events ----
    def emit(self, type_: str, **data: Any) -> None:
        self.events.append({"type": type_, **data})

    def after_commit(self, fn: Callable[[], Awaitable[None]]) -> None:
        """Run a side effect (e.g. send an email) only once the transaction has committed."""
        self._after_commit.append(fn)

    async def commit(self) -> None:
        """Commit, then run side effects and publish queued events (never for uncommitted state)."""
        await self.session.commit()
        callbacks, self._after_commit = self._after_commit, []
        for fn in callbacks:
            await fn()
        events, self.events = self.events, []
        for event in events:
            for listener in list(_listeners):
                await listener(self.workspace_id, event)
