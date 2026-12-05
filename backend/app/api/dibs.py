import uuid

from fastapi import APIRouter
from pydantic import BaseModel

from app.api.deps import CtxDep
from app.api.schemas import ConversationSummary
from app.services import conversations, dibs

router = APIRouter(prefix="/w/{workspace_id}/conversations/{ref}", tags=["dibs"])


class DibsIn(BaseModel):
    force: bool = False


class AssignIn(BaseModel):
    user_id: uuid.UUID | None
    if_unassigned: bool = False


@router.post("/dibs", response_model=ConversationSummary)
async def call_dibs(ref: str, ctx: CtxDep, body: DibsIn | None = None):
    """Call dibs (assign to me). 409 if someone else has it, unless ``force``."""
    await dibs.call_dibs(ctx, ref, force=bool(body and body.force))
    await ctx.commit()
    return await conversations.resolve(ctx, ref)


@router.post("/assign", response_model=ConversationSummary)
async def assign(ref: str, body: AssignIn, ctx: CtxDep):
    """Pass the dibs to a member, or ``user_id: null`` for No dibs."""
    await dibs.assign(ctx, ref, body.user_id, if_unassigned=body.if_unassigned)
    await ctx.commit()
    return await conversations.resolve(ctx, ref)
