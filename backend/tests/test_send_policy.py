"""Scopes + send policy: connected apps draft by default; sending is opt-in per workspace."""

from urllib.parse import parse_qs, urlsplit

import pytest

from app.models import ActorKind, MessageState, Role
from app.oauth import service as oauth
from app.oauth.models import OAuthClient
from app.services import mailboxes, messages, workspaces
from app.services.context import Ctx
from app.services.errors import Forbidden
from tests.factories import ctx_for, deliver_email, make_mailbox, make_user, make_workspace
from tests.test_oauth import DEV, REDIRECT, pkce


@pytest.fixture
async def world(db):
    maya = await make_user(db, "maya@acme.test", "Maya")
    ws = await make_workspace(db, slug="acme", owner=maya)
    mb = await make_mailbox(db, ws)
    await deliver_email(db, mb)
    db.add(OAuthClient(client_id="claude", client_name="Claude", redirect_uris=[REDIRECT]))
    await db.flush()
    return dict(maya=maya, ws=ws, mb=mb)


async def connect(client, world, scope):
    verifier, challenge = pkce()
    params = {
        "response_type": "code",
        "client_id": "claude",
        "redirect_uri": REDIRECT,
        "code_challenge": challenge,
        "code_challenge_method": "S256",
        "scope": scope,
    }
    r = await client.post(
        "/api/oauth/consent",
        params=params,
        json={"approve": True, "workspace_id": str(world["ws"].id)},
        headers=DEV,
    )
    code = parse_qs(urlsplit(r.json()["redirect_url"]).query)["code"][0]
    r = await client.post(
        "/oauth/token",
        data={
            "grant_type": "authorization_code",
            "client_id": "claude",
            "code": code,
            "redirect_uri": REDIRECT,
            "code_verifier": verifier,
        },
    )
    return r.json()


async def agent_ctx(db, token):
    info = await oauth.resolve_access_token(db, token)
    return Ctx(session=db, actor=oauth.actor_for(info))


async def test_send_scope_not_granted_unless_workspace_allows(client, world, db):
    tokens = await connect(client, world, "inbox:read inbox:write inbox:send")
    assert tokens["scope"] == "inbox:read inbox:write"
    ctx = await agent_ctx(db, tokens["access_token"])
    assert ctx.actor.kind is ActorKind.agent and ctx.actor.oauth_client_id == "claude"
    draft = await messages.save_draft(ctx, 1, body_text="Suggested reply")
    with pytest.raises(Forbidden):
        await messages.send(ctx, draft.id)


async def test_send_allowed_when_enabled_and_revoked_live(client, world, db, outbox):
    world["ws"].mcp_send_enabled = True
    await db.flush()
    tokens = await connect(client, world, "inbox:read inbox:write inbox:send")
    assert "inbox:send" in tokens["scope"].split()
    ctx = await agent_ctx(db, tokens["access_token"])
    sent = await messages.reply(ctx, 1, body_text="Sent by the assistant")
    assert sent.state is MessageState.sent and sent.via.value == "mcp"

    # Admin turns sending off: the existing token loses the capability immediately...
    world["ws"].mcp_send_enabled = False
    await db.flush()
    with pytest.raises(Forbidden) as exc:
        await messages.reply(ctx, 1, body_text="again")
    assert "turned off" in exc.value.message
    # ...and newly resolved tokens no longer carry the scope.
    assert "inbox:send" not in (await agent_ctx(db, tokens["access_token"])).actor.scopes


async def test_consent_shows_send_policy(client, world):
    _, challenge = pkce()
    r = await client.get(
        "/api/oauth/consent",
        params={
            "response_type": "code",
            "client_id": "claude",
            "redirect_uri": REDIRECT,
            "code_challenge": challenge,
            "code_challenge_method": "S256",
            "scope": "inbox:read inbox:send",
        },
        headers=DEV,
    )
    assert r.json()["workspaces"][0]["send_enabled"] is False


async def test_read_only_token_cannot_write(client, world, db):
    tokens = await connect(client, world, "inbox:read")
    ctx = await agent_ctx(db, tokens["access_token"])
    await mailboxes.list_mailboxes(ctx)
    with pytest.raises(Forbidden):
        await messages.add_note(ctx, 1, body_text="note")


async def test_connected_apps_cannot_change_workspace_settings(db, world):
    # Even an owner's token can't flip the send policy (or other admin settings).
    agent = ctx_for(db, world["ws"], world["maya"], role=Role.owner, kind=ActorKind.agent)
    with pytest.raises(Forbidden):
        await workspaces.update_workspace(agent, mcp_send_enabled=True)
    with pytest.raises(Forbidden):
        await mailboxes.create_mailbox(agent, name="Sales", from_address="sales@acme.example.com")
