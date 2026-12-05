"""Sign in with Google (OpenID Connect authorization code flow + PKCE)."""

import base64
import hashlib
import hmac
import json
import secrets
import time
from urllib.parse import urlencode

import httpx
import jwt

from app.config import get_settings
from app.services.errors import Unauthenticated

AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN_URL = "https://oauth2.googleapis.com/token"
JWKS_URL = "https://www.googleapis.com/oauth2/v3/certs"
ISSUERS = ("https://accounts.google.com", "accounts.google.com")
STATE_COOKIE = "dibs_google_oauth"
STATE_TTL = 600

_jwks_cache: tuple[float, dict] | None = None


def enabled() -> bool:
    s = get_settings()
    return bool(s.google_client_id and s.google_client_secret)


def redirect_uri() -> str:
    return f"{get_settings().public_url}/api/auth/google/callback"


# ------------------------------------------------------------------ signed state cookie


def _sign(data: bytes) -> str:
    key = get_settings().secret_key.encode()
    return hmac.new(key, data, hashlib.sha256).hexdigest()


def pack_state(payload: dict) -> str:
    raw = base64.urlsafe_b64encode(json.dumps(payload).encode())
    return f"{raw.decode()}.{_sign(raw)}"


def unpack_state(value: str | None) -> dict:
    try:
        raw, sig = (value or "").rsplit(".", 1)
        if not hmac.compare_digest(sig, _sign(raw.encode())):
            raise ValueError
        payload = json.loads(base64.urlsafe_b64decode(raw.encode()))
    except ValueError as exc:
        raise Unauthenticated("Google sign-in expired; please try again") from exc
    if payload.get("exp", 0) < time.time():
        raise Unauthenticated("Google sign-in expired; please try again")
    return payload


# ------------------------------------------------------------------ flow


def start(next_path: str) -> tuple[str, str]:
    """Returns (google_authorize_url, state_cookie_value)."""
    state, nonce, verifier = (secrets.token_urlsafe(24) for _ in range(3))
    challenge = (
        base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
    )
    params = {
        "client_id": get_settings().google_client_id,
        "response_type": "code",
        "scope": "openid email profile",
        "redirect_uri": redirect_uri(),
        "state": state,
        "nonce": nonce,
        "code_challenge": challenge,
        "code_challenge_method": "S256",
        "prompt": "select_account",
    }
    cookie = pack_state(
        {
            "state": state,
            "nonce": nonce,
            "verifier": verifier,
            "next": next_path,
            "exp": time.time() + STATE_TTL,
        }
    )
    return f"{AUTH_URL}?{urlencode(params)}", cookie


async def exchange_code(code: str, verifier: str) -> dict:
    s = get_settings()
    async with httpx.AsyncClient(timeout=10) as client:
        r = await client.post(
            TOKEN_URL,
            data={
                "code": code,
                "client_id": s.google_client_id,
                "client_secret": s.google_client_secret,
                "redirect_uri": redirect_uri(),
                "grant_type": "authorization_code",
                "code_verifier": verifier,
            },
        )
    if r.status_code != 200:
        raise Unauthenticated("Google sign-in failed")
    return r.json()


async def fetch_jwks() -> dict:
    global _jwks_cache
    if _jwks_cache and _jwks_cache[0] > time.time():
        return _jwks_cache[1]
    async with httpx.AsyncClient(timeout=10) as client:
        r = await client.get(JWKS_URL)
        r.raise_for_status()
    _jwks_cache = (time.time() + 3600, r.json())
    return _jwks_cache[1]


async def verify_id_token(id_token: str, nonce: str) -> dict:
    jwks = await fetch_jwks()
    try:
        kid = jwt.get_unverified_header(id_token).get("kid")
        jwk = next(k for k in jwks.get("keys", []) if k.get("kid") == kid)
        claims = jwt.decode(
            id_token,
            key=jwt.PyJWK(jwk).key,
            algorithms=["RS256"],
            audience=get_settings().google_client_id,
            issuer=ISSUERS,
            leeway=60,
        )
    except (StopIteration, jwt.PyJWTError) as exc:
        raise Unauthenticated("Invalid Google ID token") from exc
    if claims.get("nonce") != nonce:
        raise Unauthenticated("Invalid Google ID token")
    if not claims.get("email") or not claims.get("email_verified"):
        raise Unauthenticated("Your Google account's email address isn't verified")
    return claims


async def complete(code: str, state: str, cookie: str | None) -> tuple[dict, str]:
    """Validate the callback; returns (id_token_claims, next_path)."""
    saved = unpack_state(cookie)
    if not hmac.compare_digest(state or "", saved["state"]):
        raise Unauthenticated("Google sign-in state mismatch; please try again")
    tokens = await exchange_code(code, saved["verifier"])
    claims = await verify_id_token(tokens.get("id_token", ""), saved["nonce"])
    return claims, saved["next"]
