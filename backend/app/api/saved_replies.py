import uuid
from datetime import datetime

from fastapi import APIRouter, Response
from pydantic import BaseModel, Field

from app.api.deps import CtxDep
from app.api.schemas import ORM
from app.services import saved_replies

router = APIRouter(prefix="/w/{workspace_id}/saved-replies", tags=["saved replies"])


class SavedReplyOut(ORM):
    id: uuid.UUID
    mailbox_id: uuid.UUID | None
    title: str
    body: str
    created_at: datetime
    updated_at: datetime


class SavedReplyIn(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    body: str = Field(min_length=1)
    mailbox_id: uuid.UUID | None = None


class SavedReplyPatch(BaseModel):
    title: str | None = Field(default=None, max_length=200)
    body: str | None = None
    mailbox_id: uuid.UUID | None = None


class Rendered(BaseModel):
    body: str


@router.get("", response_model=list[SavedReplyOut])
async def list_saved_replies(
    ctx: CtxDep, mailbox_id: uuid.UUID | None = None, q: str | None = None
):
    return await saved_replies.list_saved_replies(ctx, mailbox_id=mailbox_id, q=q)


@router.post("", response_model=SavedReplyOut, status_code=201)
async def create_saved_reply(body: SavedReplyIn, ctx: CtxDep):
    sr = await saved_replies.create_saved_reply(ctx, **body.model_dump())
    await ctx.commit()
    return sr


@router.patch("/{saved_reply_id}", response_model=SavedReplyOut)
async def update_saved_reply(saved_reply_id: uuid.UUID, body: SavedReplyPatch, ctx: CtxDep):
    sr = await saved_replies.update_saved_reply(
        ctx, saved_reply_id, **body.model_dump(exclude_unset=True)
    )
    await ctx.commit()
    return sr


@router.delete("/{saved_reply_id}", status_code=204)
async def delete_saved_reply(saved_reply_id: uuid.UUID, ctx: CtxDep):
    await saved_replies.delete_saved_reply(ctx, saved_reply_id)
    await ctx.commit()
    return Response(status_code=204)


@router.get("/{saved_reply_id}/render", response_model=Rendered)
async def render_saved_reply(saved_reply_id: uuid.UUID, conversation: str, ctx: CtxDep):
    """Body with placeholders (``{{customer.first_name}}`` …) filled for a conversation."""
    return Rendered(body=await saved_replies.render(ctx, saved_reply_id, conversation))
