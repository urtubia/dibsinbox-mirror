import base64
from urllib.parse import parse_qs, urlsplit

import pytest

from app.oauth import clients
from app.oauth import service as oauth
from app.oauth.service import OAuthError
from tests.factories import make_user, make_workspace
from tests.test_oauth import DEV, pkce

CIMD = "https://app.example.com/oauth/client.json"
REDIRECT = "https://app.example.com/callback"


@pytest.fixture
def fake_fetch(monkeypatch):
    docs, calls = {}, []

    async def fetch(url):
        calls.append(url)
        if url not in docs:
            raise OAuthError("invalid_client", "Could not fetch client metadata")
        return docs[url]

    monkeypatch.setattr(clients, "fetcher", fetch)
    return docs, calls


def doc(**kw):
    return {"client_id": CIMD, "client_name": "Example", "redirect_uris": [REDIRECT], **kw}


async def test_metadata_document_client(db, fake_fetch):
    docs, calls = fake_fetch
    docs[CIMD] = doc()
    client = await oauth.get_client(db, CIMD)
    assert client.client_name == "Example" and client.source == "metadata"
    assert client.redirect_uris == [REDIRECT]
    await oauth.get_client(db, CIMD)
    assert len(calls) == 1  # cached


async def test_metadata_refetched_when_stale_and_kept_if_refresh_fails(db, fake_fetch):
    docs, calls = fake_fetch
    docs[CIMD] = doc()
    client = await oauth.get_client(db, CIMD)
    client.fetched_at = oauth.now() - clients.METADATA_TTL * 2
    docs[CIMD] = doc(client_name="Renamed")
    assert (await oauth.get_client(db, CIMD)).client_name == "Renamed"
    client.fetched_at = oauth.now() - clients.METADATA_TTL * 2
    del docs[CIMD]
    assert (await oauth.get_client(db, CIMD)).client_name == "Renamed"  # stale copy served
    assert len(calls) == 3


# Claude's real client metadata document, as published at its client_id URL (December 2026).
CLAUDE_CIMD = "https://claude.ai/oauth/mcp-oauth-client-metadata"
CLAUDE_DOC = {
    "client_id": CLAUDE_CIMD,
    "client_name": "Claude",
    "client_uri": "https://claude.ai",
    "redirect_uris": ["https://claude.ai/api/mcp/auth_callback"],
    "grant_types": [
        "authorization_code",
        "refresh_token",
        "urn:ietf:params:oauth:grant-type:jwt-bearer",
    ],
    "response_types": ["code"],
    "token_endpoint_auth_method": "none",
}


async def test_claude_metadata_document_is_accepted(db, fake_fetch):
    docs, _ = fake_fetch
    docs[CLAUDE_CIMD] = CLAUDE_DOC
    client = await oauth.get_client(db, CLAUDE_CIMD)
    assert client.client_name == "Claude"
    assert client.redirect_uris == ["https://claude.ai/api/mcp/auth_callback"]


def test_unsupported_grant_types_are_ignored_but_authorization_code_required():
    meta = {"redirect_uris": [REDIRECT]}
    clean = clients.validate_metadata(
        {**meta, "grant_types": ["refresh_token", "x", "authorization_code"]}
    )
    assert clean["grant_types"] == ["authorization_code", "refresh_token"]
    assert clients.validate_metadata(meta)["grant_types"] == ["authorization_code"]
    for bad in (["client_credentials"], ["refresh_token"], "authorization_code"):
        with pytest.raises(clients.RegistrationError):
            clients.validate_metadata({**meta, "grant_types": bad})


@pytest.mark.parametrize(
    "bad",
    [
        {"client_id": "https://other.example.com/c.json"},
        {"redirect_uris": ["http://evil.example/cb"]},
        {"redirect_uris": []},
        {"token_endpoint_auth_method": "client_secret_basic"},
        {"grant_types": ["client_credentials"]},
    ],
)
async def test_metadata_document_rejected(db, fake_fetch, bad):
    docs, _ = fake_fetch
    docs[CIMD] = doc(**bad)
    with pytest.raises(OAuthError) as exc:
        await oauth.get_client(db, CIMD)
    assert exc.value.error == "invalid_client"


async def test_authorize_with_metadata_client(client, db, fake_fetch):
    docs, _ = fake_fetch
    docs[CIMD] = doc()
    maya = await make_user(db, "maya@acme.test", "Maya")
    ws = await make_workspace(db, owner=maya)
    verifier, challenge = pkce()
    params = {
        "response_type": "code",
        "client_id": CIMD,
        "redirect_uri": REDIRECT,
        "code_challenge": challenge,
        "code_challenge_method": "S256",
    }
    r = await client.get("/oauth/authorize", params=params)
    assert r.status_code == 302 and "/consent?" in r.headers["location"]
    r = await client.post(
        "/api/oauth/consent",
        params=params,
        json={"approve": True, "workspace_id": str(ws.id)},
        headers=DEV,
    )
    code = parse_qs(urlsplit(r.json()["redirect_url"]).query)["code"][0]
    r = await client.post(
        "/oauth/token",
        data={
            "grant_type": "authorization_code",
            "client_id": CIMD,
            "code": code,
            "redirect_uri": REDIRECT,
            "code_verifier": verifier,
        },
    )
    assert r.status_code == 200, r.text


async def test_ssrf_guard_rejects_private_hosts():
    for url in (
        "https://127.0.0.1/c.json",
        "https://10.0.0.5/c.json",
        "https://169.254.169.254/latest/meta-data",
        "https://[::1]/c.json",
        "http://example.com/c.json",
    ):
        with pytest.raises(OAuthError):
            await clients.fetch_document(url)


def test_is_metadata_url():
    assert clients.is_metadata_url(CIMD)
    assert not clients.is_metadata_url("https://app.example.com")
    assert not clients.is_metadata_url("dcr_abc")
    assert not clients.is_metadata_url("http://app.example.com/c.json")


# ------------------------------------------------------------------ DCR


async def test_dcr_public_client_full_flow(client, db):
    r = await client.post(
        "/oauth/register",
        json={
            "client_name": "Claude",
            "redirect_uris": ["https://claude.ai/api/mcp/auth_callback"],
            "token_endpoint_auth_method": "none",
            "grant_types": ["authorization_code", "refresh_token"],
        },
    )
    assert r.status_code == 201, r.text
    reg = r.json()
    assert reg["client_id"].startswith("dcr_") and "client_secret" not in reg
    stored = await oauth.get_client(db, reg["client_id"])
    assert stored.client_name == "Claude"


async def test_dcr_confidential_client_must_authenticate(client, db):
    maya = await make_user(db, "maya@acme.test", "Maya")
    ws = await make_workspace(db, owner=maya)
    reg = (
        await client.post(
            "/oauth/register",
            json={
                "redirect_uris": ["http://127.0.0.1/cb"],
                "token_endpoint_auth_method": "client_secret_basic",
            },
        )
    ).json()
    verifier, challenge = pkce()
    params = {
        "response_type": "code",
        "client_id": reg["client_id"],
        "redirect_uri": "http://127.0.0.1:8123/cb",
        "code_challenge": challenge,
        "code_challenge_method": "S256",
    }
    r = await client.post(
        "/api/oauth/consent",
        params=params,
        json={"approve": True, "workspace_id": str(ws.id)},
        headers=DEV,
    )
    code = parse_qs(urlsplit(r.json()["redirect_url"]).query)["code"][0]
    form = {
        "grant_type": "authorization_code",
        "code": code,
        "redirect_uri": params["redirect_uri"],
        "code_verifier": verifier,
    }
    r = await client.post("/oauth/token", data={**form, "client_id": reg["client_id"]})
    assert r.status_code == 401 and r.json()["error"] == "invalid_client"
    basic = base64.b64encode(f"{reg['client_id']}:{reg['client_secret']}".encode()).decode()
    r = await client.post("/oauth/token", data=form, headers={"Authorization": f"Basic {basic}"})
    assert r.status_code == 200, r.text


@pytest.mark.parametrize(
    "body,error",
    [
        ({}, "invalid_redirect_uri"),
        ({"redirect_uris": ["http://example.com/cb"]}, "invalid_redirect_uri"),
        (
            {"redirect_uris": ["https://x.example/cb"], "response_types": ["token"]},
            "invalid_client_metadata",
        ),
        (
            {
                "redirect_uris": ["https://x.example/cb"],
                "token_endpoint_auth_method": "private_key_jwt",
            },
            "invalid_client_metadata",
        ),
    ],
)
async def test_dcr_validation(client, body, error):
    r = await client.post("/oauth/register", json=body)
    assert r.status_code == 400 and r.json()["error"] == error


async def test_metadata_advertises_registration(client):
    m = (await client.get("/.well-known/oauth-authorization-server")).json()
    assert m["registration_endpoint"].endswith("/oauth/register")
