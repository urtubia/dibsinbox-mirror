import uuid
from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Query
from pydantic import BaseModel

from app.api.deps import CtxDep
from app.api.schemas import (
    ActivityOut,
    AttachmentBrief,
    ConversationDetailOut,
    ConversationPage,
    ConversationSummary,
    MessageOut,
)
from app.models import ConversationStatus
from app.services import conversations
from app.services.conversations import ConversationFilter, Queue

router = APIRouter(prefix="/w/{workspace_id}/conversations", tags=["conversations"])


@router.get("", response_model=ConversationPage, response_model_by_alias=True)
async def list_conversations(
    ctx: CtxDep,
    queue: Queue = "all",
    status: Annotated[list[ConversationStatus] | None, Query()] = None,
    mailbox_id: uuid.UUID | None = None,
    assignee_id: uuid.UUID | None = None,
    tag: str | None = None,
    contact: str | None = None,
    snoozed: bool | None = None,
    cursor: str | None = None,
    limit: int = 50,
):
    """List conversations. Defaults to open, not-snoozed conversations, newest activity first."""
    f = ConversationFilter(
        queue=queue,
        statuses=status if status is not None else [ConversationStatus.open],
        mailbox_id=mailbox_id,
        assignee_id=assignee_id,
        tag=tag,
        contact_email=contact,
        snoozed=snoozed,
    )
    if snoozed:  # the Snoozed folder spans open + pending
        f.statuses = status or [ConversationStatus.open, ConversationStatus.pending]
    page = await conversations.list_conversations(ctx, f, cursor=cursor, limit=limit)
    return ConversationPage(
        items=[ConversationSummary.model_validate(c) for c in page.items],
        next_cursor=page.next_cursor,
    )


class FolderCounts(BaseModel):
    """Sidebar counts; all exclude snoozed conversations except ``snoozed``."""

    mine: int
    unassigned: int
    assigned: int
    open: int
    pending: int
    snoozed: int
    spam: int
    mailboxes: dict[str, int]  # open conversations per mailbox id


@router.get("/counts", response_model=FolderCounts)
async def folder_counts(ctx: CtxDep):
    return await conversations.folder_counts(ctx)


def detail_out(d: conversations.ConversationDetail) -> ConversationDetailOut:
    summary = ConversationSummary.model_validate(d.conversation)
    messages = []
    for m in d.messages:
        out = MessageOut.model_validate(m)
        out.attachments = [AttachmentBrief.model_validate(a) for a in d.attachments.get(m.id, [])]
        messages.append(out)
    return ConversationDetailOut(
        **summary.model_dump(),
        messages=messages,
        activity=[ActivityOut.model_validate(a) for a in d.activity],
        app_names=d.app_names,
    )


@router.get("/{ref}", response_model=ConversationDetailOut, response_model_by_alias=True)
async def get_conversation(ref: str, ctx: CtxDep):
    """``ref`` is the conversation UUID or its number (e.g. ``42``)."""
    return detail_out(await conversations.get_detail(ctx, ref))


class StatusIn(BaseModel):
    status: ConversationStatus


@router.post("/{ref}/status", response_model=ConversationSummary)
async def set_status(ref: str, body: StatusIn, ctx: CtxDep):
    await conversations.set_status(ctx, ref, body.status)
    await ctx.commit()
    return await conversations.resolve(ctx, ref)


class SnoozeIn(BaseModel):
    until: datetime


@router.post("/{ref}/snooze", response_model=ConversationSummary)
async def snooze(ref: str, body: SnoozeIn, ctx: CtxDep):
    await conversations.snooze(ctx, ref, body.until)
    await ctx.commit()
    return await conversations.resolve(ctx, ref)


@router.delete("/{ref}/snooze", response_model=ConversationSummary)
async def unsnooze(ref: str, ctx: CtxDep):
    await conversations.unsnooze(ctx, ref)
    await ctx.commit()
    return await conversations.resolve(ctx, ref)
