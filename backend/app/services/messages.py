"""Replies, internal notes and drafts, plus the outbound send pipeline.

Draft first, send second: drafts are ``messages`` rows with ``state=draft``. Sending moves a
draft through ``queued`` -> ``sent`` | ``failed``; failed sends can be retried.
"""

import html
import logging
import uuid
from datetime import UTC, datetime

import nh3
from sqlalchemy import select

from app.email.provider import get_provider
from app.email.types import Address, OutboundEmail
from app.models import (
    Conversation,
    ConversationStatus,
    Mailbox,
    Message,
    MessageKind,
    MessageState,
)
from app.services import assignment, attachments, conversations
from app.services.activity import record_activity
from app.services.context import Ctx
from app.services.errors import Conflict, Invalid
from app.services.text import make_preview
from app.services.threading import html_to_text, outbound_threading

log = logging.getLogger(__name__)

ALLOWED_TAGS = {
    "a", "b", "blockquote", "br", "code", "div", "em", "h1", "h2", "h3", "hr", "i", "li",
    "ol", "p", "pre", "s", "span", "strong", "u", "ul", "img",
}  # fmt: skip


def sanitize_html(value: str) -> str:
    return nh3.clean(
        value or "",
        tags=ALLOWED_TAGS,
        attributes={"a": {"href", "title"}, "img": {"src", "alt", "width", "height"}},
        url_schemes={"http", "https", "mailto", "cid"},
        link_rel="noopener noreferrer",
    )


def _bodies(body_html: str | None, body_text: str | None) -> tuple[str, str]:
    clean_html = sanitize_html(body_html) if body_html else ""
    text = body_text if body_text is not None else html_to_text(clean_html)
    if not clean_html and text:
        clean_html = "<p>" + html.escape(text).replace("\n", "<br>") + "</p>"
    if not text.strip() and not clean_html.strip():
        raise Invalid("Message body is empty")
    return clean_html, text


def _addresses(values: list[dict] | None) -> list[dict]:
    out = []
    for v in values or []:
        email = (v.get("email") or "").strip().lower()
        if not email or "@" not in email:
            raise Invalid(f"Invalid email address: {email!r}")
        out.append({"email": email, "name": v.get("name") or ""})
    return out


def _reply_subject(subject: str) -> str:
    s = subject or ""
    return s if s.lower().startswith("re:") else f"Re: {s}".strip()


# ------------------------------------------------------------------ notes


async def add_note(
    ctx: Ctx, ref, *, body_html: str | None = None, body_text: str | None = None
) -> Message:
    ctx.require_scope("inbox:write")
    conv = await conversations.resolve(ctx, ref)
    clean_html, text = _bodies(body_html, body_text)
    note = Message(
        workspace_id=ctx.workspace_id,
        conversation_id=conv.id,
        kind=MessageKind.note,
        state=MessageState.sent,
        via=ctx.actor.via,
        author_user_id=ctx.actor.user_id,
        oauth_client_id=ctx.actor.oauth_client_id,
        body_html=clean_html,
        body_text=text,
        body_stripped=text.strip(),
    )
    ctx.session.add(note)
    await ctx.session.flush()
    record_activity(ctx, "note.added", conversation_id=conv.id, message_id=note.id)
    ctx.emit("message.created", conversation_id=str(conv.id), message_id=str(note.id))
    return note


# ------------------------------------------------------------------ drafts


async def get_message(ctx: Ctx, message_id: uuid.UUID) -> Message:
    return await ctx.get(Message, message_id, what="Message")


async def my_draft(ctx: Ctx, conv: Conversation) -> Message | None:
    return (
        await ctx.session.execute(
            select(Message)
            .where(
                Message.conversation_id == conv.id,
                Message.state == MessageState.draft,
                Message.author_user_id == ctx.actor.user_id,
                # A connected app's draft is separate from the person's own draft.
                Message.oauth_client_id.is_(None)
                if ctx.actor.oauth_client_id is None
                else Message.oauth_client_id == ctx.actor.oauth_client_id,
            )
            .order_by(Message.created_at.desc())
            .limit(1)
        )
    ).scalar_one_or_none()


async def save_draft(
    ctx: Ctx,
    ref,
    *,
    body_html: str | None = None,
    body_text: str | None = None,
    to: list[dict] | None = None,
    cc: list[dict] | None = None,
    bcc: list[dict] | None = None,
    attachment_ids: list[uuid.UUID] | None = None,
    draft_id: uuid.UUID | None = None,
) -> Message:
    """Create or update a reply draft (one active draft per author per conversation)."""
    ctx.require_scope("inbox:write")
    conv = await conversations.resolve(ctx, ref)
    clean_html, text = _bodies(body_html, body_text)

    if draft_id is not None:
        draft = await get_message(ctx, draft_id)
        if draft.conversation_id != conv.id or draft.state != MessageState.draft:
            raise Conflict("Not an editable draft of this conversation")
    else:
        draft = await my_draft(ctx, conv)

    created = draft is None
    if draft is None:
        default_to = (
            [{"email": conv.contact.email, "name": conv.contact.name}] if conv.contact else []
        )
        draft = Message(
            workspace_id=ctx.workspace_id,
            conversation_id=conv.id,
            kind=MessageKind.reply,
            state=MessageState.draft,
            via=ctx.actor.via,
            author_user_id=ctx.actor.user_id,
            oauth_client_id=ctx.actor.oauth_client_id,
            subject=_reply_subject(conv.subject),
            to=default_to,
            cc=[],
            bcc=[],
        )
        ctx.session.add(draft)

    draft.body_html = clean_html
    draft.body_text = text
    draft.body_stripped = text.strip()
    if to is not None:
        draft.to = _addresses(to)
    if cc is not None:
        draft.cc = _addresses(cc)
    if bcc is not None:
        draft.bcc = _addresses(bcc)
    await ctx.session.flush()
    if attachment_ids:
        await attachments.attach_uploads(ctx, draft, attachment_ids)
    if created:
        record_activity(ctx, "draft.created", conversation_id=conv.id, message_id=draft.id)
    ctx.emit("draft.saved", conversation_id=str(conv.id), message_id=str(draft.id))
    return draft


async def delete_draft(ctx: Ctx, message_id: uuid.UUID) -> None:
    ctx.require_scope("inbox:write")
    draft = await get_message(ctx, message_id)
    if draft.state != MessageState.draft:
        raise Conflict("Only drafts can be deleted")
    for att in await attachments.list_for_messages(ctx, [draft.id]):
        att.message_id = None  # keep the upload; it can be attached again
    await ctx.session.delete(draft)
    ctx.emit("draft.deleted", conversation_id=str(draft.conversation_id), message_id=str(draft.id))
    await ctx.session.flush()


# ------------------------------------------------------------------ sending


def _with_signature(text: str, body_html: str, signature: str) -> tuple[str, str]:
    if not signature.strip():
        return text, body_html
    sig_html = html.escape(signature).replace("\n", "<br>")
    return f"{text.rstrip()}\n\n{signature}", f"{body_html}<p>{sig_html}</p>"


async def send(
    ctx: Ctx, message_id: uuid.UUID, *, status_after: ConversationStatus | None = None
) -> Message:
    """Send a draft (or retry a failed send). Commits: queued state is recorded first.

    Requires ``inbox:send`` — MCP clients only get it if the workspace allows sending.
    """
    await ctx.require_send()
    msg = await get_message(ctx, message_id)
    await ctx.session.execute(select(Message.id).where(Message.id == msg.id).with_for_update())
    await ctx.session.refresh(msg)
    if msg.kind != MessageKind.reply or msg.state not in (MessageState.draft, MessageState.failed):
        raise Conflict(f"Message is {msg.state.value}; only drafts or failed sends can be sent")
    if not msg.to:
        raise Invalid("Reply has no recipients")

    conv = await conversations.resolve(ctx, msg.conversation_id)
    mailbox = await ctx.session.get(Mailbox, conv.mailbox_id)
    threading = await outbound_threading(ctx.session, conv)
    domain = mailbox.from_address.partition("@")[2] or "dibsinbox.localhost"

    msg.message_id_header = msg.message_id_header or f"<{uuid.uuid4().hex}@{domain}>"
    msg.in_reply_to = threading.in_reply_to
    msg.references = " ".join(threading.references) or None
    msg.from_ = {"email": mailbox.from_address, "name": mailbox.from_name}
    msg.via = ctx.actor.via
    msg.oauth_client_id = ctx.actor.oauth_client_id or msg.oauth_client_id
    msg.state = MessageState.queued
    msg.error = None
    await ctx.session.commit()  # queued is durable before we talk to the provider

    text, body_html = _with_signature(msg.body_text, msg.body_html, mailbox.signature)
    email = OutboundEmail(
        from_=Address(mailbox.from_address, mailbox.from_name),
        to=[Address.from_dict(a) for a in msg.to],
        cc=[Address.from_dict(a) for a in msg.cc],
        bcc=[Address.from_dict(a) for a in msg.bcc],
        reply_to=Address(threading.reply_to, mailbox.from_name),
        subject=msg.subject or _reply_subject(conv.subject),
        text=text,
        html=body_html,
        message_id=msg.message_id_header,
        in_reply_to=threading.in_reply_to,
        references=threading.references,
        attachments=await attachments.load_for_send(ctx, msg),
    )
    try:
        provider_id = await get_provider().send(email)
    except Exception as exc:  # noqa: BLE001 - provider errors are recorded, not raised
        log.warning("send failed for message %s: %s", msg.id, exc)
        msg.state = MessageState.failed
        msg.error = f"{type(exc).__name__}: {exc}"[:2000]
        record_activity(ctx, "reply.failed", conversation_id=conv.id, message_id=msg.id)
        ctx.emit("message.updated", conversation_id=str(conv.id), message_id=str(msg.id))
        await ctx.commit()
        return msg

    sent_at = datetime.now(UTC)
    msg.state = MessageState.sent
    msg.provider_message_id = provider_id
    msg.sent_at = sent_at
    conv.last_message_at = sent_at
    conv.preview = make_preview(msg.body_stripped)
    record_activity(
        ctx,
        "reply.sent",
        conversation_id=conv.id,
        message_id=msg.id,
        to=[a["email"] for a in msg.to],
    )
    # Replying to an unassigned conversation assigns it to the person who replied.
    if conv.assignee_id is None and ctx.actor.user_id is not None:
        await assignment.assign(ctx, conv.id, ctx.actor.user_id)
    if status_after is not None:
        await conversations.set_status(ctx, conv.id, status_after)
    ctx.emit("message.updated", conversation_id=str(conv.id), message_id=str(msg.id))
    await ctx.commit()
    return msg


async def reply(
    ctx: Ctx,
    ref,
    *,
    body_html: str | None = None,
    body_text: str | None = None,
    to: list[dict] | None = None,
    cc: list[dict] | None = None,
    bcc: list[dict] | None = None,
    attachment_ids: list[uuid.UUID] | None = None,
    status_after: ConversationStatus | None = None,
) -> Message:
    """Write and send in one step (saves the draft first, so nothing is lost on failure)."""
    await ctx.require_send()
    draft = await save_draft(
        ctx,
        ref,
        body_html=body_html,
        body_text=body_text,
        to=to,
        cc=cc,
        bcc=bcc,
        attachment_ids=attachment_ids,
    )
    return await send(ctx, draft.id, status_after=status_after)
