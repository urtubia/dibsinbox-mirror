"""Saved replies: reusable answers, workspace-wide or per mailbox, with simple placeholders."""

import html
import re
import uuid

from sqlalchemy import or_, select

from app.models import Mailbox, SavedReply, User
from app.services.activity import record_activity
from app.services.context import Ctx
from app.services.conversations import resolve
from app.services.errors import Invalid
from app.services.messages import sanitize_html

PLACEHOLDERS = {
    "customer.name",
    "customer.first_name",
    "customer.email",
    "user.name",
    "user.first_name",
    "mailbox.name",
}
_PLACEHOLDER_RE = re.compile(r"\{\{\s*([a-z_.]+)\s*\}\}")


async def list_saved_replies(
    ctx: Ctx, *, mailbox_id: uuid.UUID | None = None, q: str | None = None
) -> list[SavedReply]:
    """Workspace-wide replies plus (if given) those of one mailbox."""
    ctx.require_scope("inbox:read")
    query = select(SavedReply).where(SavedReply.workspace_id == ctx.workspace_id)
    if mailbox_id is not None:
        query = query.where(
            or_(SavedReply.mailbox_id.is_(None), SavedReply.mailbox_id == mailbox_id)
        )
    if q:
        like = f"%{q.strip()}%"
        query = query.where(or_(SavedReply.title.ilike(like), SavedReply.body.ilike(like)))
    return list((await ctx.session.execute(query.order_by(SavedReply.title))).scalars())


async def get_saved_reply(ctx: Ctx, saved_reply_id: uuid.UUID) -> SavedReply:
    return await ctx.get(SavedReply, saved_reply_id, what="Saved reply")


async def _check_mailbox(ctx: Ctx, mailbox_id: uuid.UUID | None) -> None:
    if mailbox_id is not None:
        await ctx.get(Mailbox, mailbox_id, what="Mailbox")


def _validate(title: str, body: str) -> tuple[str, str]:
    if not title.strip():
        raise Invalid("Title is required")
    clean = sanitize_html(body)
    if not clean.strip():
        raise Invalid("Body is required")
    return title.strip(), clean


async def create_saved_reply(
    ctx: Ctx, *, title: str, body: str, mailbox_id: uuid.UUID | None = None
) -> SavedReply:
    ctx.require_scope("inbox:write")
    await _check_mailbox(ctx, mailbox_id)
    title, body = _validate(title, body)
    sr = SavedReply(workspace_id=ctx.workspace_id, mailbox_id=mailbox_id, title=title, body=body)
    ctx.session.add(sr)
    await ctx.session.flush()
    record_activity(ctx, "saved_reply.created", saved_reply_id=sr.id, title=title)
    return sr


async def update_saved_reply(ctx: Ctx, saved_reply_id: uuid.UUID, **fields) -> SavedReply:
    ctx.require_scope("inbox:write")
    sr = await get_saved_reply(ctx, saved_reply_id)
    if "mailbox_id" in fields:
        await _check_mailbox(ctx, fields["mailbox_id"])
        sr.mailbox_id = fields["mailbox_id"]
    title, body = _validate(fields.get("title") or sr.title, fields.get("body") or sr.body)
    sr.title, sr.body = title, body
    await ctx.session.flush()
    return sr


async def delete_saved_reply(ctx: Ctx, saved_reply_id: uuid.UUID) -> None:
    ctx.require_scope("inbox:write")
    sr = await get_saved_reply(ctx, saved_reply_id)
    await ctx.session.delete(sr)
    record_activity(ctx, "saved_reply.deleted", title=sr.title)
    await ctx.session.flush()


def _first(name: str) -> str:
    return name.split()[0] if name.strip() else ""


async def render(ctx: Ctx, saved_reply_id: uuid.UUID, conversation_ref) -> str:
    """Fill placeholders for a specific conversation. Unknown placeholders are left as-is."""
    ctx.require_scope("inbox:read")
    sr = await get_saved_reply(ctx, saved_reply_id)
    conv = await resolve(ctx, conversation_ref)
    user = await ctx.session.get(User, ctx.actor.user_id) if ctx.actor.user_id else None
    contact = conv.contact
    values = {
        "customer.name": contact.name if contact else "",
        "customer.first_name": _first(contact.name) if contact else "",
        "customer.email": contact.email if contact else "",
        "user.name": user.name if user else "",
        "user.first_name": _first(user.name) if user else "",
        "mailbox.name": conv.mailbox.name,
    }

    def sub(m: re.Match) -> str:
        key = m.group(1)
        return html.escape(values[key]) if key in values else m.group(0)

    return _PLACEHOLDER_RE.sub(sub, sr.body)
