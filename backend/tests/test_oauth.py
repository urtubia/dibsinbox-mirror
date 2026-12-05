import base64
import hashlib
import secrets
from urllib.parse import parse_qs, urlsplit

import pytest

from app.oauth import service as oauth
from app.oauth.models import OAuthClient
from tests.factories import make_user, make_workspace

REDIRECT = "https://claude.ai/api/mcp/auth_callback"
DEV = {"X-Dev-User": "maya@acme.test"}


def pkce():
    verifier = secrets.token_urlsafe(48)
    challenge = (
        base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
    )
    return verifier, challenge


@pytest.fixture
async def world(db):
    maya = await make_user(db, "maya@acme.test", "Maya")
    ws = await make_workspace(db, slug="acme", owner=maya)
    other = await make_workspace(db, slug="other")
    db.add(
        OAuthClient(
            client_id="claude",
            client_name="Claude",
            redirect_uris=[REDIRECT, "http://localhost/callback"],
        )
    )
    await db.flush()
    return dict(maya=maya, ws=ws, other=other)


def auth_params(challenge, **kw):
    return {
        "response_type": "code",
        "client_id": "claude",
        "redirect_uri": REDIRECT,
        "state": "xyz",
        "code_challenge": challenge,
        "code_challenge_method": "S256",
        "resource": "http://localhost:8000/mcp",
        **kw,
    }


async def get_code(client, world, challenge, **kw):
    params = auth_params(challenge, **kw)
    r = await client.post(
        "/api/oauth/consent",
        params=params,
        json={"approve": True, "workspace_id": str(world["ws"].id)},
        headers=DEV,
    )
    assert r.status_code == 200, r.text
    q = parse_qs(urlsplit(r.json()["redirect_url"]).query)
    assert q["state"] == ["xyz"] and q["iss"] == ["http://localhost:8000"]
    return q["code"][0], params["redirect_uri"]


async def token(client, **form):
    return await client.post("/oauth/token", data={"client_id": "claude", **form})


async def full_flow(client, world, **kw):
    verifier, challenge = pkce()
    code, redirect = await get_code(client, world, challenge, **kw)
    r = await token(
        client,
        grant_type="authorization_code",
        code=code,
        redirect_uri=redirect,
        code_verifier=verifier,
    )
    assert r.status_code == 200, r.text
    assert r.headers["cache-control"] == "no-store"
    return r.json()


async def test_metadata(client):
    r = await client.get("/.well-known/oauth-authorization-server")
    m = r.json()
    assert m["issuer"] == "http://localhost:8000"
    assert m["code_challenge_methods_supported"] == ["S256"]
    assert "none" in m["token_endpoint_auth_methods_supported"]
    assert m["client_id_metadata_document_supported"] is True
    assert "offline_access" in m["scopes_supported"]


async def test_authorize_hands_off_to_consent_page(client, world):
    _, challenge = pkce()
    r = await client.get("/oauth/authorize", params=auth_params(challenge))
    assert r.status_code == 302
    assert r.headers["location"].startswith("http://localhost:5173/consent?")
    assert "client_id=claude" in r.headers["location"]


async def test_authorize_bad_redirect_is_not_followed(client, world):
    _, challenge = pkce()
    r = await client.get(
        "/oauth/authorize", params=auth_params(challenge, redirect_uri="https://evil.example/cb")
    )
    assert r.status_code == 400 and "location" not in r.headers


async def test_authorize_requires_pkce(client, world):
    r = await client.get("/oauth/authorize", params=auth_params("", code_challenge_method=""))
    assert r.status_code == 302
    q = parse_qs(urlsplit(r.headers["location"]).query)
    assert q["error"] == ["invalid_request"] and q["state"] == ["xyz"]


async def test_consent_info(client, world):
    _, challenge = pkce()
    r = await client.get("/api/oauth/consent", params=auth_params(challenge), headers=DEV)
    info = r.json()
    assert info["client_name"] == "Claude"
    assert info["redirect_host"] == "claude.ai"
    assert [s["name"] for s in info["scopes"]] == ["inbox:read", "inbox:write", "offline_access"]
    assert [w["name"] for w in info["workspaces"]] == [world["ws"].name]


async def test_consent_requires_login(client, world):
    _, challenge = pkce()
    r = await client.get("/api/oauth/consent", params=auth_params(challenge))
    assert r.status_code == 401


async def test_deny(client, world):
    _, challenge = pkce()
    r = await client.post(
        "/api/oauth/consent", params=auth_params(challenge), json={"approve": False}, headers=DEV
    )
    q = parse_qs(urlsplit(r.json()["redirect_url"]).query)
    assert q["error"] == ["access_denied"]


async def test_cannot_bind_to_foreign_workspace(client, world):
    _, challenge = pkce()
    r = await client.post(
        "/api/oauth/consent",
        params=auth_params(challenge),
        json={"approve": True, "workspace_id": str(world["other"].id)},
        headers=DEV,
    )
    assert r.status_code == 404


async def test_code_flow_and_token_resolution(client, world, db):
    tokens = await full_flow(client, world)
    assert tokens["token_type"] == "Bearer"
    assert tokens["scope"] == "inbox:read inbox:write"
    assert tokens["refresh_token"]
    info = await oauth.resolve_access_token(db, tokens["access_token"])
    assert info.user.id == world["maya"].id
    assert info.workspace.id == world["ws"].id
    assert info.scopes == {"inbox:read", "inbox:write"}
    assert info.client_id == "claude"


async def test_no_refresh_token_without_offline_access(client, world):
    tokens = await full_flow(client, world, scope="inbox:read")
    assert "refresh_token" not in tokens and tokens["scope"] == "inbox:read"


async def test_wrong_verifier_and_code_reuse(client, world, db):
    verifier, challenge = pkce()
    code, redirect = await get_code(client, world, challenge)
    bad = await token(
        client,
        grant_type="authorization_code",
        code=code,
        redirect_uri=redirect,
        code_verifier=pkce()[0],
    )
    assert bad.status_code == 400 and bad.json()["error"] == "invalid_grant"
    ok = await token(
        client,
        grant_type="authorization_code",
        code=code,
        redirect_uri=redirect,
        code_verifier=verifier,
    )
    assert ok.status_code == 200
    replay = await token(
        client,
        grant_type="authorization_code",
        code=code,
        redirect_uri=redirect,
        code_verifier=verifier,
    )
    assert replay.json()["error"] == "invalid_grant"
    # Replay revokes what the code produced.
    assert await oauth.resolve_access_token(db, ok.json()["access_token"]) is None


async def test_refresh_rotation_and_reuse_detection(client, world, db):
    first = await full_flow(client, world)
    r = await token(client, grant_type="refresh_token", refresh_token=first["refresh_token"])
    assert r.status_code == 200
    second = r.json()
    assert second["refresh_token"] != first["refresh_token"]
    assert await oauth.resolve_access_token(db, second["access_token"]) is not None

    reuse = await token(client, grant_type="refresh_token", refresh_token=first["refresh_token"])
    assert reuse.status_code == 400 and reuse.json()["error"] == "invalid_grant"
    # Whole grant revoked: the new tokens die too.
    assert await oauth.resolve_access_token(db, second["access_token"]) is None
    dead = await token(client, grant_type="refresh_token", refresh_token=second["refresh_token"])
    assert dead.json()["error"] == "invalid_grant"


async def test_bad_refresh_token(client, world):
    r = await token(client, grant_type="refresh_token", refresh_token="nope")
    assert r.status_code == 400 and r.json()["error"] == "invalid_grant"


async def test_unknown_client_and_grant_type(client, world):
    r = await client.post("/oauth/token", data={"client_id": "x", "grant_type": "password"})
    assert r.status_code == 401 and r.json()["error"] == "invalid_client"
    r = await token(client, grant_type="password")
    assert r.json()["error"] == "unsupported_grant_type"


async def test_loopback_redirect_any_port(client, world):
    tokens = await full_flow(client, world, redirect_uri="http://localhost:53682/callback")
    assert tokens["access_token"]


async def test_revoke_endpoint(client, world, db):
    tokens = await full_flow(client, world)
    r = await client.post(
        "/oauth/revoke", data={"client_id": "claude", "token": tokens["refresh_token"]}
    )
    assert r.status_code == 200
    assert await oauth.resolve_access_token(db, tokens["access_token"]) is None


async def test_connected_apps(client, world, db):
    tokens = await full_flow(client, world)
    r = await client.get("/api/oauth/grants", headers=DEV)
    [grant] = r.json()
    assert grant["client_name"] == "Claude"
    r = await client.delete(f"/api/oauth/grants/{grant['id']}", headers=DEV)
    assert r.status_code == 204
    assert await oauth.resolve_access_token(db, tokens["access_token"]) is None
    assert (await client.get("/api/oauth/grants", headers=DEV)).json() == []


async def test_removed_member_loses_access(client, world, db):
    from app.models import Membership

    tokens = await full_flow(client, world)
    await db.delete(await db.get(Membership, (world["maya"].id, world["ws"].id)))
    await db.flush()
    assert await oauth.resolve_access_token(db, tokens["access_token"]) is None


def test_redirect_uri_policy():
    assert oauth.acceptable_redirect_uri(REDIRECT)
    assert oauth.acceptable_redirect_uri("http://127.0.0.1:9999/cb")
    assert not oauth.acceptable_redirect_uri("http://example.com/cb")
    assert not oauth.acceptable_redirect_uri("https://example.com/cb#frag")
    assert oauth.redirect_uri_matches(["http://127.0.0.1/cb"], "http://127.0.0.1:4000/cb")
    assert not oauth.redirect_uri_matches(["http://127.0.0.1/cb"], "http://localhost:4000/cb")
    assert not oauth.redirect_uri_matches([REDIRECT], REDIRECT + "/x")
