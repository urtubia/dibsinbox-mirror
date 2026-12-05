"""Tags: workspace-wide labels on conversations."""

import uuid

from sqlalchemy import delete, func, insert, select

from app.models import Conversation, Role, Tag, conversation_tags
from app.services.activity import record_activity
from app.services.context import Ctx
from app.services.conversations import resolve
from app.services.errors import Conflict, Invalid

COLORS = {"gray", "red", "orange", "yellow", "green", "teal", "blue", "purple", "pink"}


def _clean_name(name: str) -> str:
    name = " ".join((name or "").split()).lower()
    if not name:
        raise Invalid("Tag name is required")
    if len(name) > 100:
        raise Invalid("Tag name is too long")
    return name


async def list_tags(ctx: Ctx) -> list[tuple[Tag, int]]:
    """All tags with the number of conversations using each."""
    ctx.require_scope("inbox:read")
    rows = await ctx.session.execute(
        select(Tag, func.count(conversation_tags.c.conversation_id))
        .outerjoin(conversation_tags, conversation_tags.c.tag_id == Tag.id)
        .where(Tag.workspace_id == ctx.workspace_id)
        .group_by(Tag.id)
        .order_by(Tag.name)
    )
    return [(t, n) for t, n in rows.all()]


async def get_or_create(ctx: Ctx, name: str, color: str | None = None) -> Tag:
    name = _clean_name(name)
    tag = await ctx.session.scalar(
        select(Tag).where(Tag.workspace_id == ctx.workspace_id, Tag.name == name)
    )
    if tag is None:
        if color is not None and color not in COLORS:
            raise Invalid(f"Unknown color; use one of {sorted(COLORS)}")
        tag = Tag(workspace_id=ctx.workspace_id, name=name, color=color or "gray")
        ctx.session.add(tag)
        await ctx.session.flush()
        ctx.emit("tags.updated")
    return tag


async def create_tag(ctx: Ctx, name: str, color: str = "gray") -> Tag:
    ctx.require_scope("inbox:write")
    name = _clean_name(name)
    if await ctx.session.scalar(
        select(Tag.id).where(Tag.workspace_id == ctx.workspace_id, Tag.name == name)
    ):
        raise Conflict("Tag already exists")
    return await get_or_create(ctx, name, color)


async def update_tag(
    ctx: Ctx, tag_id: uuid.UUID, *, name: str | None = None, color: str | None = None
) -> Tag:
    ctx.require_role(Role.admin)
    tag = await ctx.get(Tag, tag_id, what="Tag")
    if name is not None:
        new = _clean_name(name)
        if new != tag.name and await ctx.session.scalar(
            select(Tag.id).where(Tag.workspace_id == ctx.workspace_id, Tag.name == new)
        ):
            raise Conflict("Tag already exists")
        tag.name = new
    if color is not None:
        if color not in COLORS:
            raise Invalid(f"Unknown color; use one of {sorted(COLORS)}")
        tag.color = color
    ctx.emit("tags.updated")
    await ctx.session.flush()
    return tag


async def delete_tag(ctx: Ctx, tag_id: uuid.UUID) -> None:
    ctx.require_role(Role.admin)
    tag = await ctx.get(Tag, tag_id, what="Tag")
    await ctx.session.delete(tag)
    record_activity(ctx, "tag.deleted", name=tag.name)
    ctx.emit("tags.updated")
    await ctx.session.flush()


async def add_tags(ctx: Ctx, ref, names: list[str]) -> Conversation:
    """Tag a conversation; unknown tag names are created on the fly."""
    ctx.require_scope("inbox:write")
    conv = await resolve(ctx, ref)
    current = {t.id for t in conv.tags}
    added = []
    for name in names:
        tag = await get_or_create(ctx, name)
        if tag.id not in current:
            await ctx.session.execute(
                insert(conversation_tags).values(conversation_id=conv.id, tag_id=tag.id)
            )
            current.add(tag.id)
            added.append(tag.name)
    if added:
        record_activity(ctx, "conversation.tagged", conversation_id=conv.id, tags=added)
        ctx.emit("conversation.updated", conversation_id=str(conv.id))
    await ctx.session.flush()
    return await resolve(ctx, conv.id)


async def remove_tags(ctx: Ctx, ref, names: list[str]) -> Conversation:
    ctx.require_scope("inbox:write")
    conv = await resolve(ctx, ref)
    wanted = {_clean_name(n) for n in names}
    to_remove = [t for t in conv.tags if t.name in wanted]
    if to_remove:
        await ctx.session.execute(
            delete(conversation_tags).where(
                conversation_tags.c.conversation_id == conv.id,
                conversation_tags.c.tag_id.in_([t.id for t in to_remove]),
            )
        )
        record_activity(
            ctx, "conversation.untagged", conversation_id=conv.id, tags=[t.name for t in to_remove]
        )
        ctx.emit("conversation.updated", conversation_id=str(conv.id))
    await ctx.session.flush()
    return await resolve(ctx, conv.id)
