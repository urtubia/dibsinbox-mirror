"""Conversation assignment: ``assignee_id`` + an activity row on every change."""

import uuid

from sqlalchemy import select

from app.models import Conversation, User
from app.services.activity import record_activity
from app.services.context import Ctx
from app.services.conversations import resolve
from app.services.errors import Conflict, Invalid
from app.services.workspaces import is_member


async def _lock(ctx: Ctx, ref) -> Conversation:
    conv = await resolve(ctx, ref)
    # Row lock: two people assigning at once serialize here, and the second sees the first.
    await ctx.session.execute(
        select(Conversation.id).where(Conversation.id == conv.id).with_for_update()
    )
    await ctx.session.refresh(conv, ["assignee_id"])
    return conv


async def assign(
    ctx: Ctx, ref, user_id: uuid.UUID | None, *, if_unassigned: bool = False
) -> Conversation:
    """Assign the conversation to ``user_id`` (None = unassign).

    With ``if_unassigned``, a conversation already assigned to someone else raises a 409
    ``already_assigned`` conflict instead of being reassigned.
    """
    ctx.require_scope("inbox:write")
    conv = await _lock(ctx, ref)
    previous = conv.assignee_id
    if previous == user_id:
        return conv
    if if_unassigned and previous is not None:
        holder = await ctx.session.get(User, previous)
        name = holder.name or holder.email
        raise Conflict(
            f"Already assigned to {name}",
            reason="already_assigned",
            assignee_id=str(previous),
            assignee_name=name,
        )
    if user_id is not None and not await is_member(ctx, user_id):
        raise Invalid("Assignee must be a member of this workspace")

    conv.assignee_id = user_id
    if user_id is None:
        record_activity(
            ctx, "conversation.unassigned", conversation_id=conv.id, **{"from": previous}
        )
    else:
        record_activity(
            ctx,
            "conversation.assigned",
            conversation_id=conv.id,
            **{"from": previous, "to": user_id, "self": user_id == ctx.actor.user_id},
        )
    ctx.emit(
        "conversation.assigned",
        conversation_id=str(conv.id),
        assignee_id=str(user_id) if user_id else None,
    )
    await ctx.session.flush()
    return conv


async def assign_to_me(ctx: Ctx, ref, *, force: bool = False) -> Conversation:
    """Assign to the acting user. Won't take over someone else's conversation unless ``force``."""
    if ctx.actor.user_id is None:
        raise Invalid("Only a person can be assigned")
    return await assign(ctx, ref, ctx.actor.user_id, if_unassigned=not force)


async def unassign(ctx: Ctx, ref) -> Conversation:
    return await assign(ctx, ref, None)
