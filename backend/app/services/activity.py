"""Activity log: the conversation timeline and the audit log in one table."""

import uuid
from typing import Any

from sqlalchemy import select

from app.models import Activity
from app.services.context import Ctx


def record_activity(
    ctx: Ctx, action: str, *, conversation_id: uuid.UUID | None = None, **data: Any
) -> Activity:
    """Record who did what. Every mutating service call should call this.

    Agent actions are attributed to the user on whose behalf they act plus the OAuth client
    ("Claude, on behalf of Maya").
    """
    row = Activity(
        workspace_id=ctx.workspace_id,
        conversation_id=conversation_id,
        actor_user_id=ctx.actor.user_id,
        actor_kind=ctx.actor.kind,
        oauth_client_id=ctx.actor.oauth_client_id,
        action=action,
        data=_jsonable(data),
    )
    ctx.session.add(row)
    return row


async def list_activity(
    ctx: Ctx, *, conversation_id: uuid.UUID | None = None, limit: int = 200
) -> list[Activity]:
    ctx.require_scope("inbox:read")
    q = select(Activity).where(Activity.workspace_id == ctx.workspace_id)
    if conversation_id is not None:
        q = q.where(Activity.conversation_id == conversation_id)
    q = q.order_by(Activity.created_at, Activity.id).limit(limit)
    return list((await ctx.session.execute(q)).scalars())


def _jsonable(value: Any) -> Any:
    if isinstance(value, dict):
        return {k: _jsonable(v) for k, v in value.items()}
    if isinstance(value, list | tuple):
        return [_jsonable(v) for v in value]
    if isinstance(value, uuid.UUID):
        return str(value)
    if hasattr(value, "isoformat"):
        return value.isoformat()
    if hasattr(value, "value"):  # enums
        return value.value
    return value
