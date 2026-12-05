"""Attachments: inbound storage, uploads for outgoing replies, authenticated downloads."""

import re
import uuid
from datetime import UTC, datetime

from sqlalchemy import select

from app.config import get_settings
from app.email.types import Attachment as EmailAttachment
from app.email.types import InboundEmail
from app.models import Attachment, Message
from app.models.base import uuid7
from app.services.activity import record_activity
from app.services.context import Ctx
from app.services.errors import Conflict, Invalid, NotFound
from app.storage import get_storage

_UNSAFE = re.compile(r"[^A-Za-z0-9._-]+")


def safe_filename(name: str) -> str:
    name = name.replace("\\", "/").rsplit("/", 1)[-1].strip() or "attachment"
    cleaned = _UNSAFE.sub("_", name).strip("._") or "attachment"
    return cleaned[:150]


def storage_key(workspace_id: uuid.UUID, attachment_id: uuid.UUID, filename: str) -> str:
    now = datetime.now(UTC)
    return f"{workspace_id}/{now:%Y/%m}/{attachment_id}/{safe_filename(filename)}"


async def _store(
    ctx: Ctx,
    *,
    filename: str,
    content_type: str,
    data: bytes,
    message_id: uuid.UUID | None,
    content_id: str | None = None,
) -> Attachment:
    attachment_id = uuid7()
    key = storage_key(ctx.workspace_id, attachment_id, filename)
    await get_storage().put(key, data, content_type)
    row = Attachment(
        id=attachment_id,
        workspace_id=ctx.workspace_id,
        message_id=message_id,
        uploaded_by_id=ctx.actor.user_id,
        filename=filename[:500] or "attachment",
        content_type=content_type or "application/octet-stream",
        size=len(data),
        content_id=content_id,
        storage_key=key,
    )
    ctx.session.add(row)
    return row


async def store_inbound_attachments(ctx: Ctx, message: Message, email: InboundEmail) -> None:
    """Inbound pipeline hook. Oversized files are skipped and noted on the timeline."""
    limit = get_settings().max_attachment_bytes
    for att in email.attachments:
        if len(att.data) > limit:
            record_activity(
                ctx,
                "attachment.skipped",
                conversation_id=message.conversation_id,
                message_id=message.id,
                filename=att.filename,
                size=len(att.data),
                reason="too_large",
            )
            continue
        await _store(
            ctx,
            filename=att.filename,
            content_type=att.content_type,
            data=att.data,
            message_id=message.id,
            content_id=att.content_id,
        )
    await ctx.session.flush()


async def upload(ctx: Ctx, *, filename: str, content_type: str, data: bytes) -> Attachment:
    """Upload a file to attach to a reply later (not yet linked to a message)."""
    ctx.require_scope("inbox:write")
    if len(data) > get_settings().max_attachment_bytes:
        raise Invalid("Attachment is too large", max_bytes=get_settings().max_attachment_bytes)
    row = await _store(
        ctx, filename=filename, content_type=content_type, data=data, message_id=None
    )
    await ctx.session.flush()
    return row


async def get_attachment(ctx: Ctx, attachment_id: uuid.UUID) -> Attachment:
    ctx.require_scope("inbox:read")
    return await ctx.get(Attachment, attachment_id, what="Attachment")


async def read(ctx: Ctx, attachment_id: uuid.UUID) -> tuple[Attachment, bytes]:
    att = await get_attachment(ctx, attachment_id)
    return att, await get_storage().get(att.storage_key)


async def attach_uploads(ctx: Ctx, message: Message, attachment_ids: list[uuid.UUID]) -> None:
    """Link previously uploaded files to a (draft) message."""
    if not attachment_ids:
        return
    rows = (
        await ctx.session.execute(
            select(Attachment).where(
                Attachment.id.in_(attachment_ids), Attachment.workspace_id == ctx.workspace_id
            )
        )
    ).scalars()
    found = {r.id: r for r in rows}
    for att_id in attachment_ids:
        att = found.get(att_id)
        if att is None:
            raise NotFound("Attachment not found", attachment_id=str(att_id))
        if att.message_id not in (None, message.id):
            raise Conflict("Attachment already belongs to another message")
        att.message_id = message.id
    await ctx.session.flush()


async def list_for_messages(ctx: Ctx, message_ids: list[uuid.UUID]) -> list[Attachment]:
    if not message_ids:
        return []
    q = select(Attachment).where(
        Attachment.workspace_id == ctx.workspace_id, Attachment.message_id.in_(message_ids)
    )
    return list((await ctx.session.execute(q.order_by(Attachment.created_at))).scalars())


async def load_for_send(ctx: Ctx, message: Message) -> list[EmailAttachment]:
    """Attachment payloads for the outbound provider."""
    out = []
    for att in await list_for_messages(ctx, [message.id]):
        data = await get_storage().get(att.storage_key)
        out.append(EmailAttachment(att.filename, att.content_type, data, att.content_id))
    return out
