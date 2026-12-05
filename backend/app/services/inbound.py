"""Inbound pipeline: webhook -> inbound_events -> parse -> thread -> conversation.

Store first, process second: the raw payload is committed before parsing, so provider retries
are idempotent (dedupe key) and parsing bugs can be fixed and the events replayed.
"""

import logging
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime

from sqlalchemy import func, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.email.provider import EmailProvider
from app.email.types import InboundEmail
from app.models import (
    ActorKind,
    Contact,
    Conversation,
    ConversationStatus,
    InboundEvent,
    Mailbox,
    Message,
    MessageKind,
    MessageState,
    Via,
)
from app.services import threading as threads
from app.services.activity import record_activity
from app.services.context import Actor, Ctx
from app.services.numbering import next_conversation_number

log = logging.getLogger(__name__)


class IngestError(Exception):
    """The email can't be ingested (e.g. no mailbox for its recipients)."""


@dataclass
class IngestResult:
    message: Message
    conversation: Conversation
    created_conversation: bool
    duplicate: bool = False


def now() -> datetime:
    return datetime.now(UTC)


async def store_event(
    session: AsyncSession, provider: str, dedupe_key: str, payload: dict
) -> tuple[uuid.UUID, bool]:
    """Insert the raw event once. Returns (event_id, created)."""
    stmt = (
        insert(InboundEvent)
        .values(id=uuid.uuid4(), provider=provider, dedupe_key=dedupe_key, payload=payload)
        .on_conflict_do_nothing(index_elements=[InboundEvent.dedupe_key])
        .returning(InboundEvent.id)
    )
    new_id = (await session.execute(stmt)).scalar_one_or_none()
    if new_id is not None:
        return new_id, True
    existing = await session.execute(
        select(InboundEvent.id).where(InboundEvent.dedupe_key == dedupe_key)
    )
    return existing.scalar_one(), False


async def process_event(
    session: AsyncSession, event_id: uuid.UUID, provider: EmailProvider
) -> IngestResult | None:
    """Parse and ingest one stored event. Commits. Errors are recorded on the event."""
    event = (
        await session.execute(
            select(InboundEvent)
            .where(InboundEvent.id == event_id)
            .with_for_update(skip_locked=True)
        )
    ).scalar_one_or_none()
    if event is None or event.processed_at is not None:
        return None  # being processed elsewhere, or already done

    event.attempts += 1
    try:
        async with session.begin_nested():
            email = await provider.parse_inbound(event.payload)
            ctx, mailbox = await _route(session, email)
            result = await ingest(ctx, mailbox, email)
    except Exception as exc:  # noqa: BLE001 - every failure is recorded for replay
        log.exception("inbound event %s failed", event_id)
        event.error = f"{type(exc).__name__}: {exc}"
        await session.commit()
        return None

    event.processed_at = now()
    event.error = None
    event.message_id = result.message.id
    await ctx.commit()
    return result


async def _route(session: AsyncSession, email: InboundEmail) -> tuple[Ctx, Mailbox]:
    recipients = email.all_recipients
    mailbox = (
        await session.execute(
            select(Mailbox).where(func.lower(Mailbox.inbound_address).in_(recipients)).limit(1)
        )
    ).scalar_one_or_none()
    if mailbox is None:
        mailbox = await threads.mailbox_from_reply_token(session, recipients)
    if mailbox is None:
        raise IngestError(f"No mailbox for recipients {recipients}")
    ctx = Ctx(
        session=session,
        actor=Actor(user_id=None, workspace_id=mailbox.workspace_id, kind=ActorKind.system),
    )
    return ctx, mailbox


async def _upsert_contact(ctx: Ctx, email: InboundEmail) -> Contact:
    addr = email.from_.email.lower()
    stmt = (
        insert(Contact)
        .values(id=uuid.uuid4(), workspace_id=ctx.workspace_id, email=addr, name=email.from_.name)
        .on_conflict_do_update(
            index_elements=[Contact.workspace_id, Contact.email],
            # Fill in a name we didn't know yet; never overwrite an existing one.
            set_={"name": func.coalesce(func.nullif(Contact.name, ""), email.from_.name)},
        )
        .returning(Contact.id)
    )
    contact_id = (await ctx.session.execute(stmt)).scalar_one()
    return await ctx.session.get(Contact, contact_id, populate_existing=True)


async def ingest(ctx: Ctx, mailbox: Mailbox, email: InboundEmail) -> IngestResult:
    session = ctx.session

    if email.message_id:
        dup = (
            await session.execute(
                select(Message).where(
                    Message.workspace_id == ctx.workspace_id,
                    Message.message_id_header == email.message_id,
                )
            )
        ).scalar_one_or_none()
        if dup is not None:
            conv = await session.get(Conversation, dup.conversation_id)
            return IngestResult(dup, conv, created_conversation=False, duplicate=True)

    contact = await _upsert_contact(ctx, email)
    conversation = await threads.find_conversation(ctx, email)
    created = conversation is None
    received_at = now()

    if conversation is None:
        conversation = Conversation(
            workspace_id=ctx.workspace_id,
            mailbox_id=mailbox.id,
            number=await next_conversation_number(session, ctx.workspace_id),
            subject=email.subject or "(no subject)",
            status=ConversationStatus.open,
            contact_id=contact.id,
            last_message_at=received_at,
        )
        session.add(conversation)
        await session.flush()
        record_activity(
            ctx,
            "conversation.created",
            conversation_id=conversation.id,
            number=conversation.number,
            mailbox_id=mailbox.id,
            contact=contact.email,
        )
    else:
        previous = conversation.status
        if previous in (ConversationStatus.closed, ConversationStatus.pending):
            conversation.status = ConversationStatus.open
            conversation.closed_at = None
            record_activity(
                ctx,
                "conversation.status_changed",
                conversation_id=conversation.id,
                **{"from": previous, "to": ConversationStatus.open, "reason": "customer_reply"},
            )
        if conversation.snoozed_until is not None:
            conversation.snoozed_until = None
            record_activity(
                ctx, "conversation.unsnoozed", conversation_id=conversation.id, reason="reply"
            )
        conversation.last_message_at = received_at

    message = Message(
        workspace_id=ctx.workspace_id,
        conversation_id=conversation.id,
        kind=MessageKind.inbound,
        state=MessageState.received,
        via=Via.email,
        contact_id=contact.id,
        from_=email.from_.as_dict(),
        to=[a.as_dict() for a in email.to],
        cc=[a.as_dict() for a in email.cc],
        subject=email.subject,
        body_html=email.html,
        body_text=email.text,
        body_stripped=threads.strip_quoted(email.text, email.html),
        message_id_header=email.message_id,
        in_reply_to=email.in_reply_to,
        references=" ".join(email.references) or None,
        sent_at=email.date,
    )
    session.add(message)
    await session.flush()

    for hook in _attachment_hooks:
        await hook(ctx, message, email)

    record_activity(
        ctx,
        "message.received",
        conversation_id=conversation.id,
        message_id=message.id,
        **{"from": contact.email},
    )
    ctx.emit(
        "conversation.created" if created else "message.created",
        conversation_id=str(conversation.id),
        message_id=str(message.id),
    )
    return IngestResult(message, conversation, created_conversation=created)


# Attachment storage registers itself here (keeps the pipeline free of S3 details).
_attachment_hooks: list = []


def add_attachment_hook(hook) -> None:
    _attachment_hooks.append(hook)


async def pending_event_ids(session: AsyncSession, *, include_failed: bool = True) -> list:
    q = select(InboundEvent.id).where(InboundEvent.processed_at.is_(None))
    if not include_failed:
        q = q.where(InboundEvent.error.is_(None))
    return list((await session.execute(q.order_by(InboundEvent.created_at))).scalars())


async def reset_event(session: AsyncSession, event_id: uuid.UUID) -> None:
    """Mark a processed event as unprocessed so it can be replayed."""
    await session.execute(
        update(InboundEvent)
        .where(InboundEvent.id == event_id)
        .values(processed_at=None, error=None, message_id=None)
    )
