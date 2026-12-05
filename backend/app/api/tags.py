import uuid

from fastapi import APIRouter, Response
from pydantic import BaseModel, Field

from app.api.deps import CtxDep
from app.api.schemas import ConversationSummary, TagOut
from app.services import tags

router = APIRouter(prefix="/w/{workspace_id}", tags=["tags"])


class TagWithCount(TagOut):
    conversation_count: int


class TagCreate(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    color: str = "gray"


class TagUpdate(BaseModel):
    name: str | None = None
    color: str | None = None


class TagNames(BaseModel):
    names: list[str] = Field(min_length=1)


@router.get("/tags", response_model=list[TagWithCount])
async def list_tags(ctx: CtxDep):
    return [
        TagWithCount(**TagOut.model_validate(t).model_dump(), conversation_count=n)
        for t, n in await tags.list_tags(ctx)
    ]


@router.post("/tags", response_model=TagOut, status_code=201)
async def create_tag(body: TagCreate, ctx: CtxDep):
    tag = await tags.create_tag(ctx, body.name, body.color)
    await ctx.commit()
    return tag


@router.patch("/tags/{tag_id}", response_model=TagOut)
async def update_tag(tag_id: uuid.UUID, body: TagUpdate, ctx: CtxDep):
    tag = await tags.update_tag(ctx, tag_id, name=body.name, color=body.color)
    await ctx.commit()
    return tag


@router.delete("/tags/{tag_id}", status_code=204)
async def delete_tag(tag_id: uuid.UUID, ctx: CtxDep):
    await tags.delete_tag(ctx, tag_id)
    await ctx.commit()
    return Response(status_code=204)


@router.post("/conversations/{ref}/tags", response_model=ConversationSummary)
async def add_tags(ref: str, body: TagNames, ctx: CtxDep):
    conv = await tags.add_tags(ctx, ref, body.names)
    await ctx.commit()
    return conv


@router.post("/conversations/{ref}/tags/remove", response_model=ConversationSummary)
async def remove_tags(ref: str, body: TagNames, ctx: CtxDep):
    conv = await tags.remove_tags(ctx, ref, body.names)
    await ctx.commit()
    return conv
