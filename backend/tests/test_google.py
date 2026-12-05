import time
from urllib.parse import parse_qs, urlparse

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa

from app.auth import google
from app.config import get_settings

CLIENT_ID = "test-client.apps.googleusercontent.com"


@pytest.fixture
def google_on(monkeypatch):
    s = get_settings()
    monkeypatch.setattr(s, "google_client_id", CLIENT_ID)
    monkeypatch.setattr(s, "google_client_secret", "secret")
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    public_jwk = jwt.algorithms.RSAAlgorithm.to_jwk(key.public_key(), as_dict=True)
    public_jwk["kid"] = "k1"

    async def fake_jwks():
        return {"keys": [public_jwk]}

    state = {}

    async def fake_exchange(code, verifier):
        state["verifier"] = verifier
        claims = {
            "iss": "https://accounts.google.com",
            "aud": CLIENT_ID,
            "sub": "123",
            "email": state.get("email", "gina@example.com"),
            "email_verified": state.get("verified", True),
            "name": "Gina Google",
            "picture": "https://example.com/gina.png",
            "nonce": state.get("nonce_override", state.get("nonce")),
            "iat": int(time.time()),
            "exp": int(time.time()) + 300,
        }
        token = jwt.encode(claims, key, algorithm="RS256", headers={"kid": "k1"})
        return {"id_token": token}

    monkeypatch.setattr(google, "fetch_jwks", fake_jwks)
    monkeypatch.setattr(google, "exchange_code", fake_exchange)
    return state


async def start(client, state):
    r = await client.get("/api/auth/google/start?next=/inbox")
    assert r.status_code == 302
    q = parse_qs(urlparse(r.headers["location"]).query)
    assert q["client_id"] == [CLIENT_ID] and q["code_challenge_method"] == ["S256"]
    assert q["redirect_uri"] == ["http://localhost:8000/api/auth/google/callback"]
    state["nonce"] = q["nonce"][0]
    return q["state"][0]


async def test_google_sign_in(client, google_on):
    assert (await client.get("/api/auth/config")).json() == {"google_enabled": True}
    st = await start(client, google_on)
    r = await client.get(f"/api/auth/google/callback?code=abc&state={st}")
    assert r.status_code == 302
    assert r.headers["location"] == "http://localhost:5173/inbox"
    me = (await client.get("/api/me")).json()["user"]
    assert me["email"] == "gina@example.com" and me["name"] == "Gina Google"
    assert me["avatar_url"] == "https://example.com/gina.png"


async def test_state_mismatch_rejected(client, google_on):
    await start(client, google_on)
    r = await client.get("/api/auth/google/callback?code=abc&state=forged")
    assert r.headers["location"].endswith("/login?error=google_failed")
    assert (await client.get("/api/me")).status_code == 401


async def test_nonce_and_unverified_email_rejected(client, google_on):
    st = await start(client, google_on)
    google_on["nonce_override"] = "other"
    r = await client.get(f"/api/auth/google/callback?code=abc&state={st}")
    assert r.headers["location"].endswith("error=google_failed")

    google_on.pop("nonce_override")
    google_on["verified"] = False
    st = await start(client, google_on)
    r = await client.get(f"/api/auth/google/callback?code=abc&state={st}")
    assert r.headers["location"].endswith("error=google_failed")


async def test_cancel_and_disabled(client):
    r = await client.get("/api/auth/google/callback?error=access_denied")
    assert r.headers["location"].endswith("error=google_cancelled")
    assert (await client.get("/api/auth/google/start")).status_code == 404
