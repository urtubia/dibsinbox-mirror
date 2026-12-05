import re
from datetime import UTC, datetime, timedelta

from sqlalchemy import select, update

from app.auth.models import AuthSession, MagicLinkToken
from app.auth.service import SESSION_COOKIE, safe_next
from app.models import Role
from tests.factories import make_user, make_workspace

XRW = {"X-Requested-With": "dibsinbox"}


def token_from(outbox) -> str:
    return re.search(r"token=([\w-]+)", outbox.sent[-1].text).group(1)


async def sign_in(client, outbox, email="maya@example.com", next_path=None):
    r = await client.post("/api/auth/magic-link", json={"email": email, "next": next_path})
    assert r.status_code == 202, r.text
    r = await client.post("/api/auth/magic-link/verify", json={"token": token_from(outbox)})
    assert r.status_code == 200, r.text
    return r


async def test_magic_link_sign_in_creates_user_and_session(client, outbox, db):
    r = await sign_in(client, outbox, "Maya.Lopez@Example.com", next_path="/inbox/42")
    assert r.json() == {"next": "/inbox/42"}
    cookie = r.headers["set-cookie"]
    assert SESSION_COOKIE in cookie and "HttpOnly" in cookie and "samesite=lax" in cookie.lower()

    [mail] = outbox.sent
    assert mail.to[0].email == "maya.lopez@example.com"
    assert "/auth/verify?token=" in mail.text

    me = (await client.get("/api/me")).json()
    assert me["user"]["email"] == "maya.lopez@example.com"
    assert me["user"]["name"] == "Maya Lopez"
    assert me["workspaces"] == []

    # Only the hash is stored.
    stored = await db.scalar(select(AuthSession.token_hash))
    assert stored != client.cookies.get(SESSION_COOKIE) and len(stored) == 64


async def test_token_is_single_use_and_expires(client, outbox, db):
    await client.post("/api/auth/magic-link", json={"email": "a@example.com"})
    token = token_from(outbox)
    assert (
        await client.post("/api/auth/magic-link/verify", json={"token": token})
    ).status_code == 200
    r = await client.post("/api/auth/magic-link/verify", json={"token": token})
    assert r.status_code == 401

    await client.post("/api/auth/magic-link", json={"email": "b@example.com"})
    token = token_from(outbox)
    await db.execute(
        update(MagicLinkToken).values(expires_at=datetime.now(UTC) - timedelta(seconds=1))
    )
    r = await client.post("/api/auth/magic-link/verify", json={"token": token})
    assert r.status_code == 401
    r = await client.post("/api/auth/magic-link/verify", json={"token": "x" * 43})
    assert r.status_code == 401


async def test_rate_limited(client, outbox):
    for _ in range(5):
        r = await client.post("/api/auth/magic-link", json={"email": "spam@example.com"})
        assert r.status_code == 202
    r = await client.post("/api/auth/magic-link", json={"email": "SPAM@example.com"})
    assert r.status_code == 429


async def test_invites_are_accepted_on_sign_in(client, outbox, db):
    owner = await make_user(db, "owner@example.com")
    ws = await make_workspace(db, slug="acme", owner=owner)
    from app.models import Invite

    db.add(Invite(workspace_id=ws.id, email="new@example.com", role=Role.admin))
    await db.flush()
    await sign_in(client, outbox, "new@example.com")
    me = (await client.get("/api/me")).json()
    assert [(w["slug"], w["role"]) for w in me["workspaces"]] == [("acme", "admin")]


async def test_csrf_header_required_for_cookie_writes(client, outbox):
    await sign_in(client, outbox)
    r = await client.post("/api/workspaces", json={"name": "Acme"})
    assert r.status_code == 403 and "X-Requested-With" in r.json()["message"]
    r = await client.post("/api/workspaces", json={"name": "Acme"}, headers=XRW)
    assert r.status_code == 201
    assert (await client.get("/api/workspaces")).status_code == 200  # reads don't need it


async def test_logout(client, outbox, db):
    await sign_in(client, outbox)
    r = await client.post("/api/auth/logout")
    assert r.status_code == 204
    client.cookies.clear()
    assert (await client.get("/api/me")).status_code == 401
    assert await db.scalar(select(AuthSession.id)) is None


async def test_expired_session_rejected(client, outbox, db):
    await sign_in(client, outbox)
    await db.execute(update(AuthSession).values(expires_at=datetime.now(UTC) - timedelta(1)))
    assert (await client.get("/api/me")).status_code == 401


async def test_update_profile(client, outbox):
    await sign_in(client, outbox)
    r = await client.patch("/api/me", json={"name": "Maya L."}, headers=XRW)
    assert r.json()["name"] == "Maya L."


def test_safe_next():
    assert safe_next("/inbox") == "/inbox"
    for bad in ("https://evil.com", "//evil.com", "/\\evil.com", "", None):
        assert safe_next(bad) == "/"


async def test_auth_config(client):
    assert (await client.get("/api/auth/config")).json() == {"google_enabled": False}
