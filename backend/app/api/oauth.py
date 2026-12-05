"""OAuth 2.1 endpoints.

``root_router`` holds the protocol endpoints (``/.well-known/...``, ``/oauth/...``);
``router`` (under ``/api``) backs the web app's consent screen and "connected apps" settings.
"""

import base64
import html
import uuid
from typing import Annotated
from urllib.parse import unquote, urlsplit

from fastapi import APIRouter, Depends, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse
from pydantic import BaseModel

from app.api.deps import CurrentUser, SessionDep
from app.config import get_settings
from app.oauth import clients
from app.oauth import service as oauth
from app.oauth.service import AuthorizeRequest, OAuthError
from app.services import workspaces
from app.services.errors import Invalid, NotFound

# Protocol endpoints are for OAuth clients, not the web app: kept out of the generated client.
root_router = APIRouter(tags=["oauth"], include_in_schema=False)
router = APIRouter(tags=["oauth"])

NO_STORE = {"Cache-Control": "no-store", "Pragma": "no-cache"}


def _oauth_json(exc: OAuthError) -> JSONResponse:
    headers = dict(NO_STORE)
    if exc.status == 401:
        headers["WWW-Authenticate"] = 'Basic realm="oauth"'
    return JSONResponse(exc.body(), status_code=exc.status, headers=headers)


def _error_page(exc: OAuthError) -> HTMLResponse:
    return HTMLResponse(
        "<!doctype html><title>Authorization error</title>"
        "<h1>This app's sign-in request is invalid</h1>"
        f"<p>{html.escape(exc.description or exc.error)}</p>",
        status_code=400,
    )


# ------------------------------------------------------------------ protocol endpoints


@root_router.get("/.well-known/oauth-authorization-server")
async def authorization_server_metadata():
    return JSONResponse(oauth.metadata(), headers={"Cache-Control": "public, max-age=3600"})


def _authorize_request(
    client_id: str = "",
    redirect_uri: str = "",
    response_type: str = "",
    scope: str = "",
    state: str = "",
    code_challenge: str = "",
    code_challenge_method: str = "",
    resource: str = "",
) -> AuthorizeRequest:
    return AuthorizeRequest(
        client_id=client_id,
        redirect_uri=redirect_uri,
        response_type=response_type,
        scope=scope,
        state=state,
        code_challenge=code_challenge,
        code_challenge_method=code_challenge_method,
        resource=resource,
    )


AuthorizeParams = Annotated[AuthorizeRequest, Depends(_authorize_request)]


@root_router.get("/oauth/authorize")
async def authorize(req: AuthorizeParams, session: SessionDep):
    """Validate, then hand off to the web app, which signs the user in and asks for consent."""
    try:
        await oauth.validate_authorize(session, req)
        await session.commit()  # keep a freshly fetched client metadata document cached
    except OAuthError as exc:
        if exc.redirect_uri:
            return RedirectResponse(exc.redirect_url(), status_code=302)
        return _error_page(exc)
    return RedirectResponse(f"{get_settings().web_url}/consent?{req.query()}", status_code=302)


def _client_credentials(request: Request, form) -> tuple[str, str | None]:
    """client_id/secret from HTTP Basic or the form body."""
    auth = request.headers.get("authorization", "")
    if auth.lower().startswith("basic "):
        try:
            cid, _, secret = base64.b64decode(auth[6:]).decode().partition(":")
            return unquote(cid), unquote(secret)
        except ValueError as exc:
            raise OAuthError("invalid_client", "Malformed Basic credentials", status=401) from exc
    return form.get("client_id", ""), form.get("client_secret")


@root_router.post("/oauth/token")
async def token(request: Request, session: SessionDep):
    form = await request.form()
    try:
        client_id, secret = _client_credentials(request, form)
        client = await oauth.get_client(session, client_id)
        if client is None:
            raise OAuthError("invalid_client", "Unknown client", status=401)
        oauth.authenticate_client(client, secret)
        grant_type = form.get("grant_type")
        if grant_type == "authorization_code":
            body = await oauth.exchange_code(
                session,
                client,
                form.get("code", ""),
                form.get("redirect_uri", ""),
                form.get("code_verifier", ""),
            )
        elif grant_type == "refresh_token":
            body = await oauth.refresh(
                session, client, form.get("refresh_token", ""), form.get("scope")
            )
        else:
            raise OAuthError("unsupported_grant_type", f"Unsupported grant_type: {grant_type}")
    except OAuthError as exc:
        await session.commit()  # persist revocations triggered by code/refresh-token replay
        return _oauth_json(exc)
    await session.commit()
    return JSONResponse(body, headers=NO_STORE)


@root_router.post("/oauth/register", status_code=201)
async def register_client(request: Request, session: SessionDep):
    """RFC 7591 Dynamic Client Registration (fallback for clients without a metadata URL)."""
    try:
        meta = await request.json()
        body = await clients.register(session, meta)
    except ValueError:
        err = clients.RegistrationError("invalid_client_metadata", "Body must be JSON")
        return JSONResponse(err.body(), status_code=400, headers=NO_STORE)
    except clients.RegistrationError as exc:
        return JSONResponse(exc.body(), status_code=400, headers=NO_STORE)
    await session.commit()
    return JSONResponse(body, status_code=201, headers=NO_STORE)


@root_router.post("/oauth/revoke")
async def revoke(request: Request, session: SessionDep):
    form = await request.form()
    try:
        client_id, secret = _client_credentials(request, form)
        client = await oauth.get_client(session, client_id) if client_id else None
        if client is not None:
            oauth.authenticate_client(client, secret)
    except OAuthError as exc:
        return _oauth_json(exc)
    await oauth.revoke_token(session, client, form.get("token", ""))
    await session.commit()
    return JSONResponse({}, headers=NO_STORE)


# ------------------------------------------------------------------ consent (web app)


class ScopeOut(BaseModel):
    name: str
    description: str


class ConsentWorkspace(BaseModel):
    id: uuid.UUID
    name: str
    role: str
    send_enabled: bool  # whether inbox:send can be granted in this workspace


class ConsentInfo(BaseModel):
    client_id: str
    client_name: str
    client_uri: str
    logo_uri: str
    redirect_host: str
    scopes: list[ScopeOut]
    workspaces: list[ConsentWorkspace]


class ConsentDecision(BaseModel):
    approve: bool
    workspace_id: uuid.UUID | None = None
    scopes: list[str] | None = None


class RedirectOut(BaseModel):
    redirect_url: str


def _as_invalid(exc: OAuthError) -> Invalid:
    return Invalid(exc.description or exc.error, oauth_error=exc.error)


@router.get("/oauth/consent", response_model=ConsentInfo)
async def consent_info(req: AuthorizeParams, user: CurrentUser, session: SessionDep):
    try:
        client, scopes = await oauth.validate_authorize(session, req)
    except OAuthError as exc:
        raise _as_invalid(exc) from exc
    rows = await workspaces.list_my_workspaces(session, user)
    return ConsentInfo(
        client_id=client.client_id,
        client_name=client.client_name or urlsplit(req.redirect_uri).hostname or client.client_id,
        client_uri=client.client_uri,
        logo_uri=client.logo_uri,
        redirect_host=urlsplit(req.redirect_uri).netloc,
        scopes=[ScopeOut(name=s, description=oauth.SCOPES[s]) for s in scopes],
        workspaces=[
            ConsentWorkspace(id=w.id, name=w.name, role=role, send_enabled=w.mcp_send_enabled)
            for w, role in rows
        ],
    )


@router.post("/oauth/consent", response_model=RedirectOut)
async def consent_decision(
    req: AuthorizeParams, body: ConsentDecision, user: CurrentUser, session: SessionDep
):
    try:
        if not body.approve:
            url = await oauth.deny(session, req)
        elif body.workspace_id is None:
            raise Invalid("Choose a workspace")
        else:
            url = await oauth.approve(session, user, req, body.workspace_id, body.scopes)
    except OAuthError as exc:
        if exc.error == "access_denied" and exc.status == 403:
            raise NotFound("Workspace not found") from exc
        raise _as_invalid(exc) from exc
    await session.commit()
    return RedirectOut(redirect_url=url)


# ------------------------------------------------------------------ connected apps


class GrantOut(BaseModel):
    id: uuid.UUID
    client_id: str
    client_name: str
    workspace_id: uuid.UUID
    scopes: list[str]
    created_at: str
    last_used_at: str | None


@router.get("/oauth/grants", response_model=list[GrantOut])
async def list_grants(user: CurrentUser, session: SessionDep):
    return [
        GrantOut(
            id=g.id,
            client_id=g.client_id,
            client_name=(c.client_name if c else "") or g.client_id,
            workspace_id=g.workspace_id,
            scopes=g.scopes.split(),
            created_at=g.created_at.isoformat(),
            last_used_at=g.last_used_at.isoformat() if g.last_used_at else None,
        )
        for g, c in await oauth.list_grants(session, user)
    ]


@router.delete("/oauth/grants/{grant_id}", status_code=204)
async def revoke_grant(grant_id: uuid.UUID, user: CurrentUser, session: SessionDep):
    if not await oauth.revoke_user_grant(session, user, grant_id):
        raise NotFound("Connection not found")
    await session.commit()
