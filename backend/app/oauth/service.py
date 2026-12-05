"""OAuth 2.1 authorization server (authorization code + PKCE, refresh-token rotation).

Web sign-in doubles as consent: ``/oauth/authorize`` validates the request and hands off to the
web app's consent page, which calls back into :func:`approve` / :func:`deny`.
"""

import base64
import hashlib
import hmac
import ipaddress
import secrets
import uuid
from dataclasses import asdict, dataclass
from datetime import UTC, datetime, timedelta
from urllib.parse import urlencode, urlsplit, urlunsplit

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.models import ActorKind, Membership, Role, User, Workspace
from app.oauth.models import OAuthAuthorizationCode, OAuthClient, OAuthGrant, OAuthToken
from app.services.context import Actor

SCOPES = {
    "inbox:read": "Read conversations, messages, contacts and tags",
    "inbox:write": "Assign, change status, tag, add notes and write drafts",
    "inbox:send": "Send email replies on your behalf",
    "offline_access": "Stay connected without signing in again",
}
DEFAULT_SCOPES = ("inbox:read", "inbox:write", "offline_access")

CODE_TTL = timedelta(minutes=2)
ACCESS_TTL = timedelta(hours=1)
REFRESH_TTL = timedelta(days=60)
TOUCH_EVERY = timedelta(minutes=5)


def now() -> datetime:
    return datetime.now(UTC)


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


class OAuthError(Exception):
    """An RFC 6749 protocol error. ``redirect_uri`` set means it may be returned to the client."""

    def __init__(
        self, error: str, description: str = "", *, status: int = 400, redirect_uri=None, state=None
    ):
        super().__init__(description or error)
        self.error, self.description, self.status = error, description, status
        self.redirect_uri, self.state = redirect_uri, state

    def body(self) -> dict:
        return {"error": self.error, "error_description": self.description}

    def redirect_url(self) -> str:
        params = {**self.body(), "iss": issuer()}
        if self.state:
            params["state"] = self.state
        return add_query(self.redirect_uri, params)


# ------------------------------------------------------------------ URLs + metadata


def issuer() -> str:
    return get_settings().public_url.rstrip("/")


def mcp_resource() -> str:
    return f"{issuer()}/mcp"


def metadata() -> dict:
    base = issuer()
    return {
        "issuer": base,
        "authorization_endpoint": f"{base}/oauth/authorize",
        "token_endpoint": f"{base}/oauth/token",
        "revocation_endpoint": f"{base}/oauth/revoke",
        "registration_endpoint": f"{base}/oauth/register",
        "scopes_supported": list(SCOPES),
        "response_types_supported": ["code"],
        "response_modes_supported": ["query"],
        "grant_types_supported": ["authorization_code", "refresh_token"],
        "code_challenge_methods_supported": ["S256"],
        "token_endpoint_auth_methods_supported": [
            "none",
            "client_secret_post",
            "client_secret_basic",
        ],
        "revocation_endpoint_auth_methods_supported": ["none", "client_secret_post"],
        "client_id_metadata_document_supported": True,
        "authorization_response_iss_parameter_supported": True,
    }


def add_query(url: str, params: dict) -> str:
    parts = urlsplit(url)
    query = "&".join(q for q in (parts.query, urlencode(params)) if q)
    return urlunsplit(parts._replace(query=query))


def is_loopback(uri: str) -> bool:
    parts = urlsplit(uri)
    if parts.scheme != "http" or not parts.hostname:
        return False
    if parts.hostname == "localhost":
        return True
    try:
        return ipaddress.ip_address(parts.hostname).is_loopback
    except ValueError:
        return False


def acceptable_redirect_uri(uri: str) -> bool:
    """Policy for any registered redirect URI: HTTPS, or a loopback address (native/CLI apps)."""
    parts = urlsplit(uri)
    if parts.fragment or not parts.hostname:
        return False
    return parts.scheme == "https" or is_loopback(uri)


def redirect_uri_matches(registered: list[str], given: str) -> bool:
    """Exact match, except loopback URIs where any port is allowed (RFC 8252 §7.3)."""
    if given in registered:
        return True
    if not is_loopback(given):
        return False
    g = urlsplit(given)
    for r in registered:
        p = urlsplit(r)
        if is_loopback(r) and (p.hostname, p.path, p.query) == (g.hostname, g.path, g.query):
            return True
    return False


# ------------------------------------------------------------------ clients


async def get_client(session: AsyncSession, client_id: str) -> OAuthClient | None:
    if not client_id:
        return None
    from app.oauth.clients import is_metadata_url, metadata_client

    if is_metadata_url(client_id):
        return await metadata_client(session, client_id)
    return await session.scalar(select(OAuthClient).where(OAuthClient.client_id == client_id))


def authenticate_client(client: OAuthClient, secret: str | None) -> None:
    if client.client_secret_hash is None:
        return  # public client: PKCE is what protects the code
    if not secret or not hmac.compare_digest(hash_token(secret), client.client_secret_hash):
        raise OAuthError("invalid_client", "Client authentication failed", status=401)


def parse_scopes(scope: str | None) -> list[str]:
    requested = (scope or "").split()
    if not requested:
        return list(DEFAULT_SCOPES)
    unknown = [s for s in requested if s not in SCOPES]
    if unknown:
        raise OAuthError("invalid_scope", f"Unknown scope: {' '.join(unknown)}")
    return list(dict.fromkeys(requested))


# ------------------------------------------------------------------ authorize


@dataclass
class AuthorizeRequest:
    client_id: str
    redirect_uri: str
    response_type: str = ""
    scope: str = ""
    state: str = ""
    code_challenge: str = ""
    code_challenge_method: str = ""
    resource: str = ""

    def query(self) -> str:
        return urlencode({k: v for k, v in asdict(self).items() if v})


async def validate_authorize(
    session: AsyncSession, req: AuthorizeRequest
) -> tuple[OAuthClient, list[str]]:
    """Errors before the redirect URI is trusted are shown to the user, never redirected."""
    client = await get_client(session, req.client_id)
    if client is None:
        raise OAuthError("invalid_client", "Unknown client")
    if not req.redirect_uri or not redirect_uri_matches(client.redirect_uris, req.redirect_uri):
        raise OAuthError("invalid_request", "redirect_uri is not registered for this client")

    def fail(error: str, description: str) -> OAuthError:
        return OAuthError(error, description, redirect_uri=req.redirect_uri, state=req.state)

    if req.response_type != "code":
        raise fail("unsupported_response_type", "response_type must be 'code'")
    if req.code_challenge_method != "S256" or not 43 <= len(req.code_challenge) <= 128:
        raise fail("invalid_request", "PKCE with code_challenge_method=S256 is required")
    if req.resource and req.resource.rstrip("/") != mcp_resource():
        raise fail("invalid_target", "Unknown resource")
    try:
        scopes = parse_scopes(req.scope)
    except OAuthError as exc:
        raise fail(exc.error, exc.description) from exc
    return client, scopes


async def approve(
    session: AsyncSession,
    user: User,
    req: AuthorizeRequest,
    workspace_id: uuid.UUID,
    scopes: list[str] | None = None,
) -> str:
    """The user consented: bind a grant to (user, workspace) and redirect back with a code."""
    _, requested = await validate_authorize(session, req)
    granted = [s for s in requested if scopes is None or s in scopes]
    if await session.get(Membership, (user.id, workspace_id)) is None:
        raise OAuthError("access_denied", "Not a member of that workspace", status=403)
    workspace = await session.get(Workspace, workspace_id)
    if not workspace.mcp_send_enabled:
        granted = [s for s in granted if s != "inbox:send"]  # only grantable if allowed
    grant = OAuthGrant(
        client_id=req.client_id,
        user_id=user.id,
        workspace_id=workspace_id,
        scopes=" ".join(granted),
        resource=req.resource or mcp_resource(),
    )
    session.add(grant)
    await session.flush()
    code = secrets.token_urlsafe(32)
    session.add(
        OAuthAuthorizationCode(
            code_hash=hash_token(code),
            grant_id=grant.id,
            redirect_uri=req.redirect_uri,
            code_challenge=req.code_challenge,
            expires_at=now() + CODE_TTL,
        )
    )
    await session.flush()
    params = {"code": code, "iss": issuer()}
    if req.state:
        params["state"] = req.state
    return add_query(req.redirect_uri, params)


async def deny(session: AsyncSession, req: AuthorizeRequest) -> str:
    await validate_authorize(session, req)
    return OAuthError(
        "access_denied",
        "The user denied the request",
        redirect_uri=req.redirect_uri,
        state=req.state,
    ).redirect_url()


# ------------------------------------------------------------------ tokens


def pkce_ok(verifier: str, challenge: str) -> bool:
    if not 43 <= len(verifier or "") <= 128:
        return False
    digest = hashlib.sha256(verifier.encode()).digest()
    computed = base64.urlsafe_b64encode(digest).rstrip(b"=").decode()
    return hmac.compare_digest(computed, challenge)


async def _issue(session: AsyncSession, grant: OAuthGrant) -> dict:
    access = secrets.token_urlsafe(32)
    t = now()
    session.add(
        OAuthToken(
            token_hash=hash_token(access),
            kind="access",
            grant_id=grant.id,
            expires_at=t + ACCESS_TTL,
        )
    )
    response = {
        "access_token": access,
        "token_type": "Bearer",
        "expires_in": int(ACCESS_TTL.total_seconds()),
        "scope": " ".join(s for s in grant.scopes.split() if s != "offline_access"),
    }
    if "offline_access" in grant.scopes.split():
        refresh = secrets.token_urlsafe(32)
        session.add(
            OAuthToken(
                token_hash=hash_token(refresh),
                kind="refresh",
                grant_id=grant.id,
                expires_at=t + REFRESH_TTL,
            )
        )
        response["refresh_token"] = refresh
    grant.last_used_at = t
    await session.flush()
    return response


async def _live_grant(session: AsyncSession, grant_id: uuid.UUID) -> OAuthGrant | None:
    grant = await session.get(OAuthGrant, grant_id)
    if grant is None or grant.revoked_at is not None:
        return None
    if await session.get(Membership, (grant.user_id, grant.workspace_id)) is None:
        return None  # removed from the workspace since consenting
    return grant


async def exchange_code(
    session: AsyncSession, client: OAuthClient, code: str, redirect_uri: str, verifier: str
) -> dict:
    row = await session.scalar(
        select(OAuthAuthorizationCode)
        .where(OAuthAuthorizationCode.code_hash == hash_token(code or ""))
        .with_for_update()
    )
    if row is None or row.expires_at < now():
        raise OAuthError("invalid_grant", "Invalid or expired authorization code")
    grant = await session.get(OAuthGrant, row.grant_id)
    if row.used_at is not None:
        # Code replay: revoke everything issued from it (RFC 6749 §4.1.2).
        await revoke_grant_tokens(session, grant)
        raise OAuthError("invalid_grant", "Authorization code already used")
    if grant is None or grant.client_id != client.client_id:
        raise OAuthError("invalid_grant", "Authorization code was issued to another client")
    if redirect_uri != row.redirect_uri:
        raise OAuthError("invalid_grant", "redirect_uri does not match")
    if not pkce_ok(verifier, row.code_challenge):
        raise OAuthError("invalid_grant", "PKCE verification failed")
    row.used_at = now()
    if await _live_grant(session, grant.id) is None:
        raise OAuthError("invalid_grant", "Authorization has been revoked")
    return await _issue(session, grant)


async def refresh(
    session: AsyncSession, client: OAuthClient, refresh_token: str, scope: str | None = None
) -> dict:
    row = await session.scalar(
        select(OAuthToken)
        .where(
            OAuthToken.token_hash == hash_token(refresh_token or ""), OAuthToken.kind == "refresh"
        )
        .with_for_update()
    )
    if row is None or row.expires_at < now():
        raise OAuthError("invalid_grant", "Invalid or expired refresh token")
    grant = await session.get(OAuthGrant, row.grant_id)
    if grant is None or grant.client_id != client.client_id:
        raise OAuthError("invalid_grant", "Refresh token was issued to another client")
    if row.used_at is not None:
        # A rotated-out token came back: assume theft and revoke the whole grant.
        await revoke_grant_tokens(session, grant)
        raise OAuthError("invalid_grant", "Refresh token already used")
    if await _live_grant(session, grant.id) is None:
        raise OAuthError("invalid_grant", "Authorization has been revoked")
    if scope:
        narrowed = scope.split()
        if not set(narrowed) <= set(grant.scopes.split()):
            raise OAuthError("invalid_scope", "Cannot widen scopes on refresh")
    row.used_at = now()
    return await _issue(session, grant)


async def revoke_grant_tokens(session: AsyncSession, grant: OAuthGrant | None) -> None:
    if grant is None:
        return
    grant.revoked_at = grant.revoked_at or now()
    await session.execute(
        update(OAuthToken)
        .where(OAuthToken.grant_id == grant.id, OAuthToken.expires_at > now())
        .values(expires_at=now())
    )
    await session.flush()


async def revoke_token(session: AsyncSession, client: OAuthClient | None, token: str) -> None:
    """RFC 7009: revoking either token revokes the grant. Unknown tokens are not an error."""
    row = await session.scalar(select(OAuthToken).where(OAuthToken.token_hash == hash_token(token)))
    if row is None:
        return
    grant = await session.get(OAuthGrant, row.grant_id)
    if grant is not None and (client is None or grant.client_id == client.client_id):
        await revoke_grant_tokens(session, grant)


# ------------------------------------------------------------------ resource-server side


@dataclass(frozen=True)
class TokenInfo:
    grant_id: uuid.UUID
    client_id: str
    user: User
    workspace: Workspace
    role: Role
    scopes: frozenset[str]


async def resolve_access_token(session: AsyncSession, token: str | None) -> TokenInfo | None:
    if not token:
        return None
    row = await session.scalar(
        select(OAuthToken).where(
            OAuthToken.token_hash == hash_token(token), OAuthToken.kind == "access"
        )
    )
    t = now()
    if row is None or row.expires_at < t:
        return None
    grant = await _live_grant(session, row.grant_id)
    if grant is None:
        return None
    if grant.last_used_at is None or t - grant.last_used_at > TOUCH_EVERY:
        grant.last_used_at = t
        await session.flush()
    membership = await session.get(Membership, (grant.user_id, grant.workspace_id))
    workspace = await session.get(Workspace, grant.workspace_id)
    scopes = frozenset(grant.scopes.split()) - {"offline_access"}
    if not workspace.mcp_send_enabled:
        scopes -= {"inbox:send"}  # the workspace turned sending off after consent
    return TokenInfo(
        grant_id=grant.id,
        client_id=grant.client_id,
        user=await session.get(User, grant.user_id),
        workspace=workspace,
        role=membership.role,
        scopes=scopes,
    )


def actor_for(info: TokenInfo) -> Actor:
    """The service-layer identity for a request made with an access token."""
    return Actor(
        user_id=info.user.id,
        workspace_id=info.workspace.id,
        kind=ActorKind.agent,
        role=info.role,
        oauth_client_id=info.client_id,
        scopes=info.scopes,
    )


# ------------------------------------------------------------------ user's connected apps


async def list_grants(
    session: AsyncSession, user: User
) -> list[tuple[OAuthGrant, OAuthClient | None]]:
    grants = (
        await session.scalars(
            select(OAuthGrant)
            .where(OAuthGrant.user_id == user.id, OAuthGrant.revoked_at.is_(None))
            .order_by(OAuthGrant.created_at.desc())
        )
    ).all()
    out = []
    for g in grants:
        # Only grants that actually produced tokens (an abandoned consent is not "connected").
        has_token = await session.scalar(
            select(OAuthToken.id).where(OAuthToken.grant_id == g.id).limit(1)
        )
        if has_token:
            out.append((g, await get_client(session, g.client_id)))
    return out


async def revoke_user_grant(session: AsyncSession, user: User, grant_id: uuid.UUID) -> bool:
    grant = await session.get(OAuthGrant, grant_id)
    if grant is None or grant.user_id != user.id:
        return False
    await revoke_grant_tokens(session, grant)
    return True
