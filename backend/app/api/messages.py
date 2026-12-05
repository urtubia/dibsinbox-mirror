import uuid

from fastapi import APIRouter, Response
from pydantic import BaseModel

from app.api.conversations import detail_out
from app.api.deps import CtxDep
from app.api.schemas import EmailAddress, MessageOut
from app.models import ConversationStatus
from app.services import conversations, messages

router = APIRouter(prefix="/w/{workspace_id}", tags=["messages"])


class NoteIn(BaseModel):
    body_html: str | None = None
    body_text: str | None = None


class DraftIn(BaseModel):
    body_html: str | None = None
    body_text: str | None = None
    to: list[EmailAddress] | None = None
    cc: list[EmailAddress] | None = None
    bcc: list[EmailAddress] | None = None
    attachment_ids: list[uuid.UUID] | None = None
    draft_id: uuid.UUID | None = None


class ReplyIn(DraftIn):
    status_after: ConversationStatus | None = None


class SendIn(BaseModel):
    status_after: ConversationStatus | None = None


def _dump(addrs):
    return [a.model_dump() for a in addrs] if addrs is not None else None


def _message_out(ctx, detail, message_id) -> MessageOut:
    out = detail_out(detail)
    return next(m for m in out.messages if m.id == message_id)


@router.post(
    "/conversations/{ref}/notes",
    response_model=MessageOut,
    response_model_by_alias=True,
    status_code=201,
)
async def add_note(ref: str, body: NoteIn, ctx: CtxDep):
    note = await messages.add_note(ctx, ref, body_html=body.body_html, body_text=body.body_text)
    await ctx.commit()
    return _message_out(ctx, await conversations.get_detail(ctx, ref), note.id)


@router.put("/conversations/{ref}/draft", response_model=MessageOut, response_model_by_alias=True)
async def save_draft(ref: str, body: DraftIn, ctx: CtxDep):
    """Create or update my reply draft for this conversation (autosave)."""
    draft = await messages.save_draft(
        ctx,
        ref,
        body_html=body.body_html,
        body_text=body.body_text,
        to=_dump(body.to),
        cc=_dump(body.cc),
        bcc=_dump(body.bcc),
        attachment_ids=body.attachment_ids,
        draft_id=body.draft_id,
    )
    await ctx.commit()
    return _message_out(ctx, await conversations.get_detail(ctx, ref), draft.id)


@router.post(
    "/conversations/{ref}/replies",
    response_model=MessageOut,
    response_model_by_alias=True,
    status_code=201,
)
async def reply(ref: str, body: ReplyIn, ctx: CtxDep):
    """Write and send a reply. Check ``state``: ``sent`` or ``failed`` (with ``error``)."""
    msg = await messages.reply(
        ctx,
        ref,
        body_html=body.body_html,
        body_text=body.body_text,
        to=_dump(body.to),
        cc=_dump(body.cc),
        bcc=_dump(body.bcc),
        attachment_ids=body.attachment_ids,
        status_after=body.status_after,
    )
    return _message_out(ctx, await conversations.get_detail(ctx, ref), msg.id)


@router.post("/messages/{message_id}/send", response_model=MessageOut, response_model_by_alias=True)
async def send(message_id: uuid.UUID, ctx: CtxDep, body: SendIn | None = None):
    """Send a draft, or retry a failed send."""
    msg = await messages.send(ctx, message_id, status_after=body.status_after if body else None)
    return _message_out(ctx, await conversations.get_detail(ctx, msg.conversation_id), msg.id)


@router.delete("/messages/{message_id}", status_code=204)
async def delete_draft(message_id: uuid.UUID, ctx: CtxDep):
    await messages.delete_draft(ctx, message_id)
    await ctx.commit()
    return Response(status_code=204)
