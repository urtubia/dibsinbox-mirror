import uuid

from fastapi import APIRouter
from pydantic import BaseModel

from app.api.deps import CtxDep
from app.api.schemas import ConversationSummary
from app.services import assignment, conversations

router = APIRouter(prefix="/w/{workspace_id}/conversations/{ref}", tags=["assignment"])


class AssignToMeIn(BaseModel):
    force: bool = False


class AssignIn(BaseModel):
    user_id: uuid.UUID | None
    if_unassigned: bool = False


@router.post("/assign-to-me", response_model=ConversationSummary)
async def assign_to_me(ref: str, ctx: CtxDep, body: AssignToMeIn | None = None):
    """Assign to me. 409 ``already_assigned`` if someone else has it, unless ``force``."""
    await assignment.assign_to_me(ctx, ref, force=bool(body and body.force))
    await ctx.commit()
    return await conversations.resolve(ctx, ref)


@router.post("/assign", response_model=ConversationSummary)
async def assign(ref: str, body: AssignIn, ctx: CtxDep):
    """Assign to a workspace member, or ``user_id: null`` to unassign."""
    await assignment.assign(ctx, ref, body.user_id, if_unassigned=body.if_unassigned)
    await ctx.commit()
    return await conversations.resolve(ctx, ref)
