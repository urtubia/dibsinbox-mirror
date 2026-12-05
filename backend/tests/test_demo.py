"""The demo seed (used for the manual's screenshots) keeps working as the services evolve."""

import pytest
from sqlalchemy import func, select

from app.demo import CLAUDE_CLIENT_ID, DemoExists, reset, seed
from app.models import (
    ActorKind,
    Conversation,
    ConversationStatus,
    Message,
    MessageKind,
    MessageState,
    User,
)
from app.oauth import service as oauth
from app.services import conversations
from tests.factories import ctx_for


async def test_seed_demo(db, outbox):
    ws = await seed(db)
    convs = (await db.scalars(select(Conversation).where(Conversation.workspace_id == ws.id))).all()
    by_status = {s: sum(c.status == s for c in convs) for s in ConversationStatus}
    assert len(convs) == 10
    assert by_status[ConversationStatus.closed] == 1
    assert by_status[ConversationStatus.spam] == 1
    assert sum(c.snoozed_until is not None for c in convs) == 1
    # The customer's answer threaded onto Priya's reply and reopened the conversation.
    brakes = next(c for c in convs if c.subject.startswith("Brakes"))
    assert brakes.status == ConversationStatus.open
    n = await db.scalar(select(func.count()).where(Message.conversation_id == brakes.id))
    assert n == 3
    # A draft written by Claude for a teammate to review.
    draft = await db.scalar(
        select(Message).where(
            Message.state == MessageState.draft, Message.kind == MessageKind.reply
        )
    )
    assert draft is not None and draft.oauth_client_id
    # The conversation names the app, so the UI can say "Maya Chen via Claude".
    ctx = ctx_for(db, ws, None, kind=ActorKind.system)
    detail = await conversations.get_detail(ctx, draft.conversation_id)
    assert detail.app_names == {CLAUDE_CLIENT_ID: "Claude"}
    # Maya's settings list the Claude connection.
    maya = await db.get(User, draft.author_user_id)
    grants = await oauth.list_grants(db, maya)
    assert [c.client_name for _, c in grants] == ["Claude"]
    # Newest conversation first, spread over time.
    newest = max(convs, key=lambda c: c.last_message_at)
    assert newest.subject == "Tubeless conversion?"

    with pytest.raises(DemoExists):
        await seed(db)
    # --reset: delete and seed again from scratch.
    assert await reset(db)
    again = await seed(db)
    assert again.id != ws.id
