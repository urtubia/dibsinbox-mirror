import asyncio

import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Activity, Conversation, Role
from app.services import assignment
from app.services.errors import Conflict, Invalid
from tests.factories import (
    add_member,
    ctx_for,
    deliver_email,
    make_mailbox,
    make_user,
    make_workspace,
)

MAYA = {"X-Dev-User": "maya@acme.test"}
SAM = {"X-Dev-User": "sam@acme.test"}


@pytest.fixture
async def world(db):
    maya = await make_user(db, "maya@acme.test", "Maya")
    sam = await make_user(db, "sam@acme.test", "Sam")
    ws = await make_workspace(db, slug="acme", owner=maya)
    await add_member(db, ws, sam)
    mb = await make_mailbox(db, ws)
    conv = (await deliver_email(db, mb)).conversation
    return dict(maya=maya, sam=sam, ws=ws, conv=conv)


async def test_assign_to_me_then_conflict_then_force(client, world):
    base = f"/api/w/{world['ws'].id}/conversations/1"
    r = await client.post(f"{base}/assign-to-me", headers=MAYA)
    assert r.status_code == 200 and r.json()["assignee"]["name"] == "Maya"

    r = await client.post(f"{base}/assign-to-me", headers=SAM)
    assert r.status_code == 409
    assert r.json()["reason"] == "already_assigned"
    assert r.json()["assignee_name"] == "Maya"
    assert r.json()["message"] == "Already assigned to Maya"

    r = await client.post(f"{base}/assign-to-me", json={"force": True}, headers=SAM)
    assert r.status_code == 200 and r.json()["assignee"]["name"] == "Sam"


async def test_reassign_and_unassign(client, world):
    base = f"/api/w/{world['ws'].id}/conversations/1"
    r = await client.post(f"{base}/assign", json={"user_id": str(world["sam"].id)}, headers=MAYA)
    assert r.json()["assignee"]["email"] == "sam@acme.test"
    r = await client.post(f"{base}/assign", json={"user_id": None}, headers=MAYA)
    assert r.json()["assignee"] is None

    d = (await client.get(base, headers=MAYA)).json()
    acts = [(a["action"], a["data"]) for a in d["activity"] if "assign" in a["action"]]
    assert acts == [
        (
            "conversation.assigned",
            {"from": None, "to": str(world["sam"].id), "self": False},
        ),
        ("conversation.unassigned", {"from": str(world["sam"].id)}),
    ]


async def test_cannot_assign_non_member(db, world):
    stranger = await make_user(db, "x@else.test")
    with pytest.raises(Invalid):
        await assignment.assign(ctx_for(db, world["ws"], world["maya"]), 1, stranger.id)


async def test_noop_assignment_records_nothing(db, world):
    ctx = ctx_for(db, world["ws"], world["maya"])
    await assignment.assign_to_me(ctx, 1)
    await assignment.assign_to_me(ctx, 1)
    from sqlalchemy import func, select

    n = await db.scalar(
        select(func.count()).where(
            Activity.conversation_id == world["conv"].id,
            Activity.action == "conversation.assigned",
        )
    )
    assert n == 1


async def test_simultaneous_assign_to_me_exactly_one_wins(engine):
    """Two people click "Assign to me" at the same moment, in separate transactions."""
    async with AsyncSession(engine, expire_on_commit=False) as s:
        maya = await make_user(s, "race-maya@acme.test")
        sam = await make_user(s, "race-sam@acme.test")
        ws = await make_workspace(s, owner=maya)
        await add_member(s, ws, sam, Role.member)
        mb = await make_mailbox(s, ws)
        conv = (await deliver_email(s, mb)).conversation
        await s.commit()
    try:

        async def attempt(user):
            async with AsyncSession(engine) as s:
                try:
                    await assignment.assign_to_me(ctx_for(s, ws, user), conv.id)
                    await s.commit()
                    return user.id
                except Conflict:
                    await s.rollback()
                    return None

        results = await asyncio.gather(attempt(maya), attempt(sam))
        winners = [r for r in results if r]
        assert len(winners) == 1
        async with AsyncSession(engine) as s:
            assert (await s.get(Conversation, conv.id)).assignee_id == winners[0]
    finally:
        async with AsyncSession(engine) as s, s.begin():
            await s.execute(text("DELETE FROM workspaces WHERE id = :id"), {"id": ws.id})
            await s.execute(
                text("DELETE FROM users WHERE email LIKE 'race-%'"),
            )
