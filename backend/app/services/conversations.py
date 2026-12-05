"""Conversations: queues, filters, detail, status and snooze."""

import base64
import contextlib
import uuid
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Literal

from sqlalchemy import Select, and_, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.models import (
    Activity,
    ActorKind,
    Attachment,
    Conversation,
    ConversationStatus,
    Mailbox,
    Message,
    Tag,
    conversation_tags,
)
from app.services.activity import record_activity
from app.services.context import Actor, Ctx
from app.services.errors import Invalid, NotFound

Queue = Literal["all", "mine", "unassigned", "assigned"]


def now() -> datetime:
    return datetime.now(UTC)


@dataclass
class ConversationFilter:
    queue: Queue = "all"
    statuses: list[ConversationStatus] = field(default_factory=lambda: [ConversationStatus.open])
    mailbox_id: uuid.UUID | None = None
    assignee_id: uuid.UUID | None = None
    tag: str | None = None  # tag id or name
    contact_email: str | None = None
    # None: hide currently-snoozed conversations. True: only snoozed. False: include all.
    snoozed: bool | None = None
    conversation_ids: list[uuid.UUID] | None = None  # used by search


@dataclass
class Page:
    items: list[Conversation]
    next_cursor: str | None


def _encode_cursor(c: Conversation) -> str:
    raw = f"{c.last_message_at.isoformat()}|{c.id}"
    return base64.urlsafe_b64encode(raw.encode()).decode()


def _decode_cursor(cursor: str) -> tuple[datetime, uuid.UUID]:
    try:
        ts, cid = base64.urlsafe_b64decode(cursor.encode()).decode().split("|")
        return datetime.fromisoformat(ts), uuid.UUID(cid)
    except Exception as exc:
        raise Invalid("Invalid cursor") from exc


def _filtered(ctx: Ctx, f: ConversationFilter) -> Select:
    q = select(Conversation).where(Conversation.workspace_id == ctx.workspace_id)
    if f.statuses:
        q = q.where(Conversation.status.in_(f.statuses))
    if f.queue == "mine":
        q = q.where(Conversation.assignee_id == ctx.actor.user_id)
    elif f.queue == "unassigned":
        q = q.where(Conversation.assignee_id.is_(None))
    elif f.queue == "assigned":
        q = q.where(Conversation.assignee_id.is_not(None))
    if f.assignee_id:
        q = q.where(Conversation.assignee_id == f.assignee_id)
    if f.mailbox_id:
        q = q.where(Conversation.mailbox_id == f.mailbox_id)
    if f.tag:
        tag_match = Tag.name == f.tag
        with contextlib.suppress(ValueError):
            tag_match = or_(tag_match, Tag.id == uuid.UUID(f.tag))
        q = q.where(
            Conversation.id.in_(
                select(conversation_tags.c.conversation_id)
                .join(Tag, Tag.id == conversation_tags.c.tag_id)
                .where(Tag.workspace_id == ctx.workspace_id, tag_match)
            )
        )
    if f.contact_email:
        from app.models import Contact

        q = q.where(
            Conversation.contact_id.in_(
                select(Contact.id).where(
                    Contact.workspace_id == ctx.workspace_id,
                    Contact.email == f.contact_email.lower(),
                )
            )
        )
    t = now()
    if f.snoozed is None:
        q = q.where(or_(Conversation.snoozed_until.is_(None), Conversation.snoozed_until <= t))
    elif f.snoozed:
        q = q.where(Conversation.snoozed_until > t)
    if f.conversation_ids is not None:
        q = q.where(Conversation.id.in_(f.conversation_ids))
    return q


def _with_relations(q: Select) -> Select:
    return q.options(
        selectinload(Conversation.assignee),
        selectinload(Conversation.contact),
        selectinload(Conversation.tags),
        selectinload(Conversation.mailbox),
    )


async def list_conversations(
    ctx: Ctx, f: ConversationFilter, *, cursor: str | None = None, limit: int = 50
) -> Page:
    ctx.require_scope("inbox:read")
    limit = max(1, min(limit, 100))
    q = _filtered(ctx, f)
    if cursor:
        ts, cid = _decode_cursor(cursor)
        q = q.where(
            or_(
                Conversation.last_message_at < ts,
                and_(Conversation.last_message_at == ts, Conversation.id < cid),
            )
        )
    q = q.order_by(Conversation.last_message_at.desc(), Conversation.id.desc()).limit(limit + 1)
    rows = list((await ctx.session.execute(_with_relations(q))).scalars())
    next_cursor = _encode_cursor(rows[limit - 1]) if len(rows) > limit else None
    return Page(items=rows[:limit], next_cursor=next_cursor)


async def resolve(ctx: Ctx, ref: str | uuid.UUID | int) -> Conversation:
    """Find a conversation by UUID or by its human number (#123)."""
    if isinstance(ref, uuid.UUID):
        conv_id = ref
    else:
        text = str(ref).strip().lstrip("#")
        if text.isdigit():
            conv_id = await ctx.session.scalar(
                select(Conversation.id).where(
                    Conversation.workspace_id == ctx.workspace_id,
                    Conversation.number == int(text),
                )
            )
            if conv_id is None:
                raise NotFound("Conversation not found")
        else:
            try:
                conv_id = uuid.UUID(text)
            except ValueError as exc:
                raise NotFound("Conversation not found") from exc
    q = _with_relations(
        select(Conversation).where(
            Conversation.id == conv_id, Conversation.workspace_id == ctx.workspace_id
        )
    )
    conv = (
        await ctx.session.execute(q.execution_options(populate_existing=True))
    ).scalar_one_or_none()
    if conv is None:
        raise NotFound("Conversation not found")
    return conv


@dataclass
class ConversationDetail:
    conversation: Conversation
    messages: list[Message]
    attachments: dict[uuid.UUID, list[Attachment]]
    activity: list[Activity]
    # Display names of the connected apps (OAuth clients) that wrote messages or acted here.
    app_names: dict[str, str]


async def get_detail(ctx: Ctx, ref: str | uuid.UUID | int) -> ConversationDetail:
    ctx.require_scope("inbox:read")
    conv = await resolve(ctx, ref)
    messages = list(
        (
            await ctx.session.execute(
                # Drafts (incl. Claude's) and failed sends are visible to the whole team.
                select(Message)
                .where(Message.conversation_id == conv.id)
                .order_by(Message.created_at, Message.id)
            )
        ).scalars()
    )
    atts = (
        await ctx.session.execute(
            select(Attachment).where(Attachment.message_id.in_([m.id for m in messages]))
        )
    ).scalars()
    by_message: dict[uuid.UUID, list[Attachment]] = {}
    for a in atts:
        by_message.setdefault(a.message_id, []).append(a)
    activity = list(
        (
            await ctx.session.execute(
                select(Activity)
                .where(Activity.conversation_id == conv.id)
                .order_by(Activity.created_at, Activity.id)
            )
        ).scalars()
    )
    from app.oauth.models import OAuthClient

    client_ids = {x.oauth_client_id for x in [*messages, *activity] if x.oauth_client_id}
    app_names = {}
    if client_ids:
        rows = await ctx.session.execute(
            select(OAuthClient.client_id, OAuthClient.client_name).where(
                OAuthClient.client_id.in_(client_ids)
            )
        )
        app_names = {cid: name for cid, name in rows if name}
    return ConversationDetail(conv, messages, by_message, activity, app_names)


# ------------------------------------------------------------------ status & snooze


async def set_status(
    ctx: Ctx, ref: str | uuid.UUID | int, status: ConversationStatus
) -> Conversation:
    ctx.require_scope("inbox:write")
    conv = await resolve(ctx, ref)
    previous = conv.status
    if previous == status:
        return conv
    conv.status = status
    conv.closed_at = now() if status == ConversationStatus.closed else None
    if status in (ConversationStatus.closed, ConversationStatus.spam):
        conv.snoozed_until = None
    record_activity(
        ctx,
        "conversation.status_changed",
        conversation_id=conv.id,
        **{"from": previous, "to": status},
    )
    ctx.emit("conversation.updated", conversation_id=str(conv.id))
    await ctx.session.flush()
    return conv


async def snooze(ctx: Ctx, ref: str | uuid.UUID | int, until: datetime) -> Conversation:
    ctx.require_scope("inbox:write")
    if until.tzinfo is None:
        raise Invalid("Snooze time must include a timezone")
    if until <= now():
        raise Invalid("Snooze time must be in the future")
    conv = await resolve(ctx, ref)
    if conv.status in (ConversationStatus.closed, ConversationStatus.spam):
        raise Invalid(f"Can't snooze a {conv.status.value} conversation")
    conv.snoozed_until = until
    record_activity(ctx, "conversation.snoozed", conversation_id=conv.id, until=until)
    ctx.emit("conversation.updated", conversation_id=str(conv.id))
    await ctx.session.flush()
    return conv


async def unsnooze(ctx: Ctx, ref: str | uuid.UUID | int) -> Conversation:
    ctx.require_scope("inbox:write")
    conv = await resolve(ctx, ref)
    if conv.snoozed_until is not None:
        conv.snoozed_until = None
        record_activity(ctx, "conversation.unsnoozed", conversation_id=conv.id, reason="manual")
        ctx.emit("conversation.updated", conversation_id=str(conv.id))
        await ctx.session.flush()
    return conv


async def wake_snoozed(session: AsyncSession) -> int:
    """Background job: snooze time is up -> back in the active queues. Returns count."""
    due = list(
        (
            await session.execute(
                select(Conversation)
                .where(Conversation.snoozed_until.is_not(None), Conversation.snoozed_until <= now())
                .with_for_update(skip_locked=True)
                .limit(500)
            )
        ).scalars()
    )
    contexts: dict[uuid.UUID, Ctx] = {}
    for conv in due:
        ctx = contexts.setdefault(
            conv.workspace_id,
            Ctx(
                session, Actor(user_id=None, workspace_id=conv.workspace_id, kind=ActorKind.system)
            ),
        )
        conv.snoozed_until = None
        if conv.status == ConversationStatus.pending:
            conv.status = ConversationStatus.open
        record_activity(ctx, "conversation.unsnoozed", conversation_id=conv.id, reason="timer")
        ctx.emit("conversation.updated", conversation_id=str(conv.id))
    for ctx in contexts.values():
        await ctx.commit()
    if not contexts:
        await session.commit()
    return len(due)


# ------------------------------------------------------------------ counts


async def folder_counts(ctx: Ctx) -> dict:
    ctx.require_scope("inbox:read")
    t = now()
    not_snoozed = or_(Conversation.snoozed_until.is_(None), Conversation.snoozed_until <= t)
    base = Conversation.workspace_id == ctx.workspace_id
    is_open = Conversation.status == ConversationStatus.open

    def count_if(cond):
        return func.count().filter(cond)

    row = (
        await ctx.session.execute(
            select(
                count_if(and_(is_open, not_snoozed, Conversation.assignee_id == ctx.actor.user_id)),
                count_if(and_(is_open, not_snoozed, Conversation.assignee_id.is_(None))),
                count_if(and_(is_open, not_snoozed, Conversation.assignee_id.is_not(None))),
                count_if(and_(is_open, not_snoozed)),
                count_if(and_(Conversation.status == ConversationStatus.pending, not_snoozed)),
                count_if(Conversation.snoozed_until > t),
                count_if(Conversation.status == ConversationStatus.spam),
            ).where(base)
        )
    ).one()
    per_mailbox = (
        await ctx.session.execute(
            select(Mailbox.id, func.count(Conversation.id))
            .outerjoin(
                Conversation,
                and_(Conversation.mailbox_id == Mailbox.id, is_open, not_snoozed),
            )
            .where(Mailbox.workspace_id == ctx.workspace_id)
            .group_by(Mailbox.id)
        )
    ).all()
    keys = ["mine", "unassigned", "assigned", "open", "pending", "snoozed", "spam"]
    return {
        **dict(zip(keys, row, strict=True)),
        "mailboxes": {str(mid): n for mid, n in per_mailbox},
    }
