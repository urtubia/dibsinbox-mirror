import uuid
from typing import Annotated

from fastapi import APIRouter, Query
from pydantic import BaseModel

from app.api.deps import CtxDep
from app.api.schemas import ConversationSummary
from app.models import ConversationStatus
from app.services import search as search_service
from app.services.conversations import Queue

router = APIRouter(prefix="/w/{workspace_id}", tags=["search"])


class SearchOut(BaseModel):
    items: list[ConversationSummary]
    has_more: bool


@router.get("/search", response_model=SearchOut)
async def search_conversations(
    ctx: CtxDep,
    q: str,
    queue: Queue = "all",
    status: Annotated[list[ConversationStatus] | None, Query()] = None,
    mailbox_id: uuid.UUID | None = None,
    tag: str | None = None,
    limit: int = 25,
    offset: int = 0,
):
    """Search subject, customer, messages and notes. Excludes spam unless ``status=spam``."""
    f = search_service.default_filter()
    f.queue = queue
    if status:
        f.statuses = status
    f.mailbox_id = mailbox_id
    f.tag = tag
    result = await search_service.search(ctx, q, f, limit=limit, offset=offset)
    return SearchOut(
        items=[ConversationSummary.model_validate(c) for c in result.items],
        has_more=result.has_more,
    )
