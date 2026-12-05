import json
from urllib.parse import parse_qs, urlsplit

import pytest

from app.oauth.models import OAuthClient
from tests.factories import make_user, make_workspace
from tests.test_oauth import DEV, REDIRECT, pkce

HEADERS = {"Accept": "application/json, text/event-stream", "Content-Type": "application/json"}


def running(app):
    # Entered inside each test: the SDK's task group must exit in the task that entered it.
    return app.state.mcp.session_manager.run()


@pytest.fixture
async def world(db):
    maya = await make_user(db, "maya@acme.test", "Maya")
    ws = await make_workspace(db, slug="acme", owner=maya)
    db.add(OAuthClient(client_id="claude", client_name="Claude", redirect_uris=[REDIRECT]))
    await db.flush()
    return dict(maya=maya, ws=ws)


async def get_token(client, world, scope="inbox:read inbox:write"):
    verifier, challenge = pkce()
    params = {
        "response_type": "code",
        "client_id": "claude",
        "redirect_uri": REDIRECT,
        "code_challenge": challenge,
        "code_challenge_method": "S256",
        "scope": scope,
        "resource": "http://localhost:8000/mcp",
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
    return r.json()["access_token"]


class Mcp:
    def __init__(self, client, token):
        self.client, self.token, self.n = client, token, 0

    async def rpc(self, method, params=None):
        self.n += 1
        r = await self.client.post(
            "/mcp",
            json={"jsonrpc": "2.0", "id": self.n, "method": method, "params": params or {}},
            headers={**HEADERS, "Authorization": f"Bearer {self.token}"},
        )
        assert r.status_code == 200, r.text
        body = r.json()
        assert "error" not in body, body
        return body["result"]

    async def call(self, name, **arguments):
        result = await self.rpc("tools/call", {"name": name, "arguments": arguments})
        text = result["content"][0]["text"] if result["content"] else ""
        if result.get("isError"):
            raise AssertionError(text)
        return result.get("structuredContent") or json.loads(text)

    async def call_error(self, name, **arguments):
        result = await self.rpc("tools/call", {"name": name, "arguments": arguments})
        assert result.get("isError"), result
        return result["content"][0]["text"]


@pytest.fixture
async def mcp(app, client, world):
    return Mcp(client, await get_token(client, world))


async def test_unauthenticated_gets_401_with_resource_metadata(client):
    r = await client.post(
        "/mcp", json={"jsonrpc": "2.0", "id": 1, "method": "ping"}, headers=HEADERS
    )
    assert r.status_code == 401
    assert r.headers["www-authenticate"] == (
        'Bearer resource_metadata="http://localhost:8000/.well-known/oauth-protected-resource/mcp"'
    )
    r = await client.post(
        "/mcp",
        json={"jsonrpc": "2.0", "id": 1, "method": "ping"},
        headers={**HEADERS, "Authorization": "Bearer nope"},
    )
    assert r.status_code == 401 and 'error="invalid_token"' in r.headers["www-authenticate"]


async def test_protected_resource_metadata(client):
    for path in (
        "/.well-known/oauth-protected-resource/mcp",
        "/.well-known/oauth-protected-resource",
    ):
        m = (await client.get(path)).json()
        assert m["resource"] == "http://localhost:8000/mcp"
        assert m["authorization_servers"][0] == "http://localhost:8000"


async def test_initialize_and_list_tools(app, mcp):
    async with running(app):
        await _initialize_and_list(mcp)


async def _initialize_and_list(mcp):
    init = await mcp.rpc(
        "initialize",
        {
            "protocolVersion": "2025-06-18",
            "capabilities": {},
            "clientInfo": {"name": "test", "version": "1"},
        },
    )
    assert init["serverInfo"]["name"] == "team-inbox"
    names = {t["name"] for t in (await mcp.rpc("tools/list"))["tools"]}
    assert "whoami" in names


async def test_whoami_reflects_token(app, mcp, world):
    async with running(app):
        me = await mcp.call("whoami")
    assert me["user"]["email"] == "maya@acme.test"
    assert me["workspace"]["id"] == str(world["ws"].id)
    assert me["scopes"] == ["inbox:read", "inbox:write"] and me["can_send"] is False


# ------------------------------------------------------------------ read tools (#26)


@pytest.fixture
async def inbox(db, world):
    from app.services import assignment, messages
    from tests.factories import add_member, ctx_for, deliver_email, make_mailbox

    sam = await make_user(db, "sam@acme.test", "Sam")
    await add_member(db, world["ws"], sam)
    support = await make_mailbox(db, world["ws"], "Support")
    billing = await make_mailbox(db, world["ws"], "Billing")
    await deliver_email(db, support, subject="Order late", text="Where is order 1234?")
    await deliver_email(
        db, billing, subject="Refund please", text="Refund my invoice", from_email="pat@example.com"
    )
    human = ctx_for(db, world["ws"], world["maya"])
    await assignment.assign_to_me(human, 1)
    await messages.add_note(human, 1, body_text="Checked the warehouse")
    await human.commit()
    return dict(sam=sam, support=support, billing=billing)


async def test_list_conversations_filters(app, mcp, inbox):
    async with running(app):
        all_ = await mcp.call("list_conversations")
        assert [c["number"] for c in all_["conversations"]] == [2, 1]
        first = all_["conversations"][1]
        assert first["assignee"] == "Maya" and first["mailbox"] == "Support"
        assert first["customer"] == "Casey Customer <customer@example.com>"
        mine = await mcp.call("list_conversations", queue="mine")
        assert [c["number"] for c in mine["conversations"]] == [1]
        unassigned = await mcp.call("list_conversations", queue="unassigned")
        assert [c["number"] for c in unassigned["conversations"]] == [2]
        billing = await mcp.call("list_conversations", mailbox="billing")
        assert [c["number"] for c in billing["conversations"]] == [2]
        err = await mcp.call_error("list_conversations", mailbox="nope")
        assert "list_mailboxes" in err


async def test_get_conversation(app, mcp, inbox):
    async with running(app):
        conv = await mcp.call("get_conversation", number=1)
        assert conv["subject"] == "Order late"
        kinds = [(m["kind"], m.get("author") or m.get("from")) for m in conv["messages"]]
        assert kinds == [("inbound", "Casey Customer <customer@example.com>"), ("note", "Maya")]
        assert "order 1234" in conv["messages"][0]["text"]
        err = await mcp.call_error("get_conversation", number=999)
        assert "not found" in err.lower()


async def test_search_and_lists(app, mcp, inbox):
    async with running(app):
        found = await mcp.call("search_conversations", query="refund")
        assert [c["number"] for c in found["conversations"]] == [2]
        mbs = await mcp.call("list_mailboxes")
        assert {m["name"] for m in mbs["mailboxes"]} == {"Support", "Billing"}
        members = await mcp.call("list_members")
        assert {m["email"] for m in members["members"]} == {"maya@acme.test", "sam@acme.test"}
        assert (await mcp.call("list_saved_replies"))["saved_replies"] == []


async def test_read_tools_need_read_scope(app, client, world, inbox):
    token = await get_token(client, world, scope="offline_access inbox:write")
    async with running(app):
        err = await Mcp(client, token).call_error("list_conversations")
        assert "inbox:read" in err
