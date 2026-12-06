from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import update

from app.auth import policy
from app.auth.models import MagicLinkToken
from app.config import Settings, get_settings
from app.models import Invite, Role
from tests.factories import make_user, make_workspace
from tests.test_auth import XRW, sign_in, token_from
from tests.test_google import google_on, start  # noqa: F401 - fixture

ADMIN = "boss@ourco.com"


@pytest.fixture
def restricted(monkeypatch):
    """Production-like rules: invite-only sign-in, only instance admins create workspaces."""
    s = get_settings()
    monkeypatch.setattr(s, "signup_mode", "invite_only")
    monkeypatch.setattr(s, "workspace_creation", "admins")
    monkeypatch.setattr(s, "instance_admin_emails", f" {ADMIN.upper()} , other@ourco.com")
    monkeypatch.setattr(s, "signup_allowed_emails", "friend@else.com")
    monkeypatch.setattr(s, "signup_allowed_domains", "@partner.com")
    # Registered so tests may change them directly and still get them restored.
    monkeypatch.setattr(s, "signin_limit_per_ip", 0)
    monkeypatch.setattr(s, "signin_daily_email_cap", 0)
    return s


async def ask(client, email):
    r = await client.post("/api/auth/magic-link", json={"email": email})
    assert r.status_code == 202, r.text
    return r


# ---- defaults ----


def test_defaults_are_open_in_dev_and_restricted_in_production():
    dev = Settings(_env_file=None, app_env="dev")
    assert (dev.signup_mode, dev.workspace_creation) == ("open", "anyone")
    assert (dev.signin_limit_per_ip, dev.signin_daily_email_cap) == (0, 0)
    prod = Settings(
        _env_file=None,
        app_env="prod",
        secret_key="x" * 40,
        email_provider="resend",
        resend_api_key="re_1",
    )
    assert (prod.signup_mode, prod.workspace_creation) == ("invite_only", "admins")
    assert (prod.signin_limit_per_ip, prod.signin_daily_email_cap) == (10, 50)
    explicit = Settings(_env_file=None, app_env="dev", signup_mode="closed")
    assert explicit.signup_mode == "closed"


# ---- who can sign in ----


async def test_invite_only_sends_links_only_to_known_addresses(client, outbox, db, restricted):
    existing = await make_user(db, email="old@ourco.com")
    owner = await make_user(db, email="owner@ourco.com")
    ws = await make_workspace(db, owner=owner)
    db.add(Invite(workspace_id=ws.id, email="newbie@ourco.com", role=Role.member))
    await db.flush()

    allowed = [
        ADMIN,
        existing.email.upper(),
        "newbie@ourco.com",
        "friend@else.com",
        "anyone@partner.com",
    ]
    for email in allowed:
        await ask(client, email)
    assert [m.to[0].email for m in outbox.sent] == [e.lower() for e in allowed]

    # Refused: same response, nothing sent, no token stored.
    await ask(client, "stranger@random.com")
    await ask(client, "x@sub.partner.com")
    assert len(outbox.sent) == len(allowed)


async def test_closed_mode_only_existing_accounts_and_admins(client, outbox, db, restricted):
    restricted.signup_mode = "closed"
    await make_user(db, email="old@ourco.com")
    owner = await make_user(db, email="owner@ourco.com")
    ws = await make_workspace(db, owner=owner)
    db.add(Invite(workspace_id=ws.id, email="newbie@ourco.com", role=Role.member))
    await db.flush()

    for email in ("old@ourco.com", ADMIN, "newbie@ourco.com", "friend@else.com"):
        await ask(client, email)
    assert [m.to[0].email for m in outbox.sent] == ["old@ourco.com", ADMIN]


async def test_invited_person_signs_in_and_joins(client, outbox, db, restricted):
    owner = await make_user(db, email="owner@ourco.com")
    ws = await make_workspace(db, owner=owner)
    db.add(Invite(workspace_id=ws.id, email="newbie@ourco.com", role=Role.member))
    await db.flush()

    await sign_in(client, outbox, "newbie@ourco.com")
    me = (await client.get("/api/me")).json()
    assert [w["id"] for w in me["workspaces"]] == [str(ws.id)]
    assert me["can_create_workspace"] is False

    # An invitation sent while already signed in applies on the next /me.
    other = await make_workspace(db, owner=owner)
    db.add(Invite(workspace_id=other.id, email="newbie@ourco.com", role=Role.member))
    await db.flush()
    me = (await client.get("/api/me")).json()
    assert {w["id"] for w in me["workspaces"]} == {str(ws.id), str(other.id)}


async def test_google_sign_in_follows_the_rules(client, db, restricted, google_on):  # noqa: F811
    st = await start(client, google_on)
    r = await client.get(f"/api/auth/google/callback?code=abc&state={st}")
    assert r.headers["location"].endswith("/login?error=not_invited")
    assert (await client.get("/api/me")).status_code == 401

    restricted.signup_allowed_emails = "gina@example.com"
    st = await start(client, google_on)
    r = await client.get(f"/api/auth/google/callback?code=abc&state={st}")
    assert r.headers["location"] == "http://localhost:5173/inbox"


# ---- who can create a workspace ----


async def test_workspace_creation_rules(client, outbox, db, restricted):
    await sign_in(client, outbox, "friend@else.com")  # allowlisted, not an admin
    assert (await client.get("/api/me")).json()["can_create_workspace"] is False
    r = await client.post("/api/workspaces", json={"name": "Nope"}, headers=XRW)
    assert r.status_code == 403
    assert "Ask your team admin" in r.json()["message"]

    restricted.workspace_creation = "allowlisted"
    assert (await client.get("/api/me")).json()["can_create_workspace"] is True
    r = await client.post("/api/workspaces", json={"name": "Friends"}, headers=XRW)
    assert r.status_code == 201

    await client.post("/api/auth/logout", headers=XRW)
    restricted.workspace_creation = "admins"
    await sign_in(client, outbox, ADMIN)
    assert (await client.get("/api/me")).json()["can_create_workspace"] is True
    r = await client.post("/api/workspaces", json={"name": "Ours"}, headers=XRW)
    assert r.status_code == 201


# ---- limits ----


async def test_ip_limit(client, outbox, restricted):
    restricted.signup_mode = "open"
    restricted.signin_limit_per_ip = 3
    for i in range(3):
        await ask(client, f"u{i}@example.com")
    r = await client.post("/api/auth/magic-link", json={"email": "u9@example.com"})
    assert r.status_code == 429
    assert len(outbox.sent) == 3


async def test_daily_cap_counts_links_and_invites(client, outbox, db, restricted):
    restricted.signup_mode = "open"
    restricted.signin_daily_email_cap = 3
    await ask(client, "a@example.com")
    await ask(client, "b@example.com")
    # Yesterday's links don't count.
    await db.execute(
        update(MagicLinkToken)
        .where(MagicLinkToken.email == "a@example.com")
        .values(created_at=datetime.now(UTC) - timedelta(days=1, hours=1))
    )
    owner = await make_user(db, email="owner@ourco.com")
    ws = await make_workspace(db, owner=owner)
    db.add(Invite(workspace_id=ws.id, email="x@ourco.com", role=Role.member))
    await db.flush()

    await ask(client, "c@example.com")  # 1 link + 1 invite today before this one
    r = await client.post("/api/auth/magic-link", json={"email": "d@example.com"})
    assert r.status_code == 429
    assert "tomorrow" in r.json()["message"]
    assert [m.to[0].email for m in outbox.sent] == [
        "a@example.com",
        "b@example.com",
        "c@example.com",
    ]


async def test_invitation_email_held_back_by_cap_but_invite_kept(client, outbox, db, restricted):
    await sign_in(client, outbox, ADMIN)
    ws = (await client.post("/api/workspaces", json={"name": "Ours"}, headers=XRW)).json()
    restricted.signin_daily_email_cap = 1  # the admin's own link already used it
    sent_before = len(outbox.sent)
    r = await client.post(
        f"/api/w/{ws['id']}/invites", json={"email": "new@ourco.com"}, headers=XRW
    )
    assert r.status_code == 201, r.text
    assert len(outbox.sent) == sent_before
    invites = (await client.get(f"/api/w/{ws['id']}/invites")).json()
    assert [i["email"] for i in invites] == ["new@ourco.com"]


# ---- CAPTCHA ----


async def test_turnstile(client, outbox, monkeypatch):
    s = get_settings()
    assert (await client.get("/api/auth/config")).json()["turnstile_site_key"] is None
    monkeypatch.setattr(s, "turnstile_site_key", "site-key")
    monkeypatch.setattr(s, "turnstile_secret_key", "secret-key")
    assert (await client.get("/api/auth/config")).json()["turnstile_site_key"] == "site-key"

    seen = {}

    async def fake_verify(token, ip=""):
        seen["args"] = (token, ip)
        return token == "good"

    monkeypatch.setattr(policy, "verify_captcha", fake_verify)
    r = await client.post("/api/auth/magic-link", json={"email": "a@example.com"})
    assert r.status_code == 403
    r = await client.post(
        "/api/auth/magic-link", json={"email": "a@example.com", "captcha_token": "good"}
    )
    assert r.status_code == 202 and seen["args"][0] == "good"
    assert token_from(outbox)


async def test_verify_captcha_calls_cloudflare(monkeypatch):
    import httpx

    s = get_settings()
    assert await policy.verify_captcha(None) is True  # not configured
    monkeypatch.setattr(s, "turnstile_site_key", "site-key")
    monkeypatch.setattr(s, "turnstile_secret_key", "secret-key")
    assert await policy.verify_captcha(None) is False

    def handler(request: httpx.Request):
        assert str(request.url) == policy.TURNSTILE_VERIFY_URL
        body = request.content.decode()
        assert "secret=secret-key" in body and "remoteip=1.2.3.4" in body
        return httpx.Response(200, json={"success": "response=good" in body})

    real = httpx.AsyncClient
    monkeypatch.setattr(
        httpx, "AsyncClient", lambda **kw: real(transport=httpx.MockTransport(handler), **kw)
    )
    assert await policy.verify_captcha("good", "1.2.3.4") is True
    assert await policy.verify_captcha("bad", "1.2.3.4") is False
