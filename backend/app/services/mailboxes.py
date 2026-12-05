"""Mailboxes: a shared address (support@theirco.com) forwarded to our inbound address."""

import uuid

from sqlalchemy import func, select

from app.config import get_settings
from app.models import Conversation, Mailbox, Role, SavedReply
from app.services.activity import record_activity
from app.services.context import Ctx
from app.services.errors import Conflict, Invalid
from app.services.workspaces import get_workspace, slugify


async def _inbound_address(ctx: Ctx, name: str) -> str:
    ws = await get_workspace(ctx)
    domain = get_settings().inbound_domain
    base = f"{ws.slug}-{slugify(name)}"[:60]
    address, n = f"{base}@{domain}", 1
    while await ctx.session.scalar(
        select(Mailbox.id).where(func.lower(Mailbox.inbound_address) == address)
    ):
        n += 1
        address = f"{base}-{n}@{domain}"
    return address


async def list_mailboxes(ctx: Ctx) -> list[Mailbox]:
    ctx.require_scope("inbox:read")
    rows = await ctx.session.execute(
        select(Mailbox).where(Mailbox.workspace_id == ctx.workspace_id).order_by(Mailbox.name)
    )
    return list(rows.scalars())


async def get_mailbox(ctx: Ctx, mailbox_id: uuid.UUID) -> Mailbox:
    return await ctx.get(Mailbox, mailbox_id, what="Mailbox")


async def create_mailbox(
    ctx: Ctx, *, name: str, from_address: str, from_name: str = "", signature: str = ""
) -> Mailbox:
    ctx.require_role(Role.admin)
    if not name.strip():
        raise Invalid("Mailbox name is required")
    mb = Mailbox(
        workspace_id=ctx.workspace_id,
        name=name.strip(),
        inbound_address=await _inbound_address(ctx, name),
        from_address=from_address.strip().lower(),
        from_name=from_name.strip(),
        signature=signature,
    )
    ctx.session.add(mb)
    await ctx.session.flush()
    record_activity(ctx, "mailbox.created", mailbox_id=mb.id, name=mb.name)
    ctx.emit("mailboxes.updated")
    return mb


async def update_mailbox(ctx: Ctx, mailbox_id: uuid.UUID, **fields) -> Mailbox:
    ctx.require_role(Role.admin)
    mb = await get_mailbox(ctx, mailbox_id)
    changed = []
    for key in ("name", "from_address", "from_name", "signature"):
        value = fields.get(key)
        if value is None:
            continue
        if key == "from_address":
            value = value.strip().lower()
        if key == "name" and not value.strip():
            raise Invalid("Mailbox name is required")
        if getattr(mb, key) != value:
            setattr(mb, key, value)
            changed.append(key)
    if changed:
        record_activity(ctx, "mailbox.updated", mailbox_id=mb.id, fields=changed)
        ctx.emit("mailboxes.updated")
    await ctx.session.flush()
    return mb


async def delete_mailbox(ctx: Ctx, mailbox_id: uuid.UUID) -> None:
    ctx.require_role(Role.admin)
    mb = await get_mailbox(ctx, mailbox_id)
    has_conversations = await ctx.session.scalar(
        select(Conversation.id).where(Conversation.mailbox_id == mb.id).limit(1)
    )
    if has_conversations:
        raise Conflict("Mailbox has conversations; it can't be deleted")
    await ctx.session.execute(SavedReply.__table__.delete().where(SavedReply.mailbox_id == mb.id))
    await ctx.session.delete(mb)
    record_activity(ctx, "mailbox.deleted", mailbox_id=mailbox_id, name=mb.name)
    ctx.emit("mailboxes.updated")
    await ctx.session.flush()
