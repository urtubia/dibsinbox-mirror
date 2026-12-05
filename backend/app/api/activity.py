import uuid

from fastapi import APIRouter

from app.api.deps import CtxDep
from app.api.schemas import ActivityOut
from app.services import activity

router = APIRouter(prefix="/w/{workspace_id}", tags=["activity"])


@router.get("/activity", response_model=list[ActivityOut])
async def list_activity(ctx: CtxDep, conversation_id: uuid.UUID | None = None):
    return await activity.list_activity(ctx, conversation_id=conversation_id)
