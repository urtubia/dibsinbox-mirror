"""Human-friendly per-workspace conversation numbers (#1, #2, ...)."""

import uuid

from sqlalchemy import update
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Workspace


async def next_conversation_number(session: AsyncSession, workspace_id: uuid.UUID) -> int:
    """Atomically allocate the next number.

    ``UPDATE ... RETURNING`` takes a row lock on the workspace, so concurrent transactions
    serialize on it and can never receive the same number.
    """
    result = await session.execute(
        update(Workspace)
        .where(Workspace.id == workspace_id)
        .values(conversation_seq=Workspace.conversation_seq + 1)
        .returning(Workspace.conversation_seq)
    )
    return result.scalar_one()
