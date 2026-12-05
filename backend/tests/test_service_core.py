import pytest

from app.models import ActorKind, Mailbox, Role, Via
from app.services.activity import list_activity, record_activity
from app.services.context import add_event_listener, clear_event_listeners
from app.services.errors import Forbidden, NotFound
from tests.factories import add_member, ctx_for, make_mailbox, make_user, make_workspace


async def test_ctx_get_hides_other_workspaces(db):
    maya = await make_user(db)
    a = await make_workspace(db, owner=maya)
    b = await make_workspace(db, owner=maya)
    mb_b = await make_mailbox(db, b)
    ctx_a = ctx_for(db, a, maya)
    with pytest.raises(NotFound):
        await ctx_a.get(Mailbox, mb_b.id)
    assert (await ctx_for(db, b, maya).get(Mailbox, mb_b.id)).id == mb_b.id


async def test_require_role_and_scope(db):
    u = await make_user(db)
    ws = await make_workspace(db)
    member = ctx_for(db, ws, u, role=Role.member, scopes={"inbox:read"})
    with pytest.raises(Forbidden):
        member.require_role(Role.admin)
    member.require_role(Role.member)
    member.require_scope("inbox:read")
    with pytest.raises(Forbidden):
        member.require_scope("inbox:send")


async def test_activity_attributes_agent_on_behalf_of_user(db):
    maya = await make_user(db)
    ws = await make_workspace(db, owner=maya)
    ctx = ctx_for(db, ws, maya, kind=ActorKind.agent, oauth_client_id="https://claude.ai/oauth")
    assert ctx.actor.via is Via.mcp
    record_activity(ctx, "note.added", note="hi")
    await db.flush()
    [row] = await list_activity(ctx)
    assert row.actor_user_id == maya.id
    assert row.actor_kind is ActorKind.agent
    assert row.oauth_client_id == "https://claude.ai/oauth"
    assert row.data == {"note": "hi"}


async def test_events_published_only_after_commit(db):
    u = await make_user(db)
    ws = await make_workspace(db, owner=u)
    ctx = ctx_for(db, ws, u)
    seen = []

    async def listener(workspace_id, event):
        seen.append((workspace_id, event))

    add_event_listener(listener)
    try:
        ctx.emit("conversation.updated", id="x")
        assert seen == []
        await ctx.commit()
        assert seen == [(ws.id, {"type": "conversation.updated", "id": "x"})]
        await ctx.commit()
        assert len(seen) == 1  # not re-sent
    finally:
        clear_event_listeners()


async def test_api_requires_auth_and_membership(client, db):
    maya = await make_user(db)
    ws = await make_workspace(db, owner=maya)
    r = await client.get(f"/api/w/{ws.id}/activity")
    assert r.status_code == 401
    assert r.json()["error"] == "unauthenticated"

    r = await client.get(f"/api/w/{ws.id}/activity", headers={"X-Dev-User": "maya@acme.test"})
    assert r.status_code == 200

    stranger = {"X-Dev-User": "stranger@else.test"}
    r = await client.get(f"/api/w/{ws.id}/activity", headers=stranger)
    assert r.status_code == 404


async def test_dev_user_header_disabled_in_prod(client, db, monkeypatch):
    from app.config import get_settings

    maya = await make_user(db)
    ws = await make_workspace(db, owner=maya)
    await add_member(db, ws, await make_user(db, "x@acme.test"), Role.member)
    monkeypatch.setattr(get_settings(), "app_env", "prod")
    r = await client.get(f"/api/w/{ws.id}/activity", headers={"X-Dev-User": "maya@acme.test"})
    assert r.status_code == 401
