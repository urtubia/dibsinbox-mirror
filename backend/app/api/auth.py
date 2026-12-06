from fastapi import APIRouter, Request, Response
from fastapi.responses import RedirectResponse
from pydantic import BaseModel, EmailStr, Field

from app.api.deps import CurrentUser, SessionDep
from app.api.workspaces import MyWorkspaceOut, UserOut, _mine
from app.auth import google, policy
from app.auth import service as auth
from app.config import get_settings
from app.services import workspaces
from app.services.errors import Forbidden, NotFound, Unauthenticated

router = APIRouter(tags=["auth"])


class MagicLinkIn(BaseModel):
    email: EmailStr
    next: str | None = None
    captcha_token: str | None = Field(default=None, max_length=4096)


class VerifyIn(BaseModel):
    token: str = Field(min_length=10, max_length=200)


class VerifyOut(BaseModel):
    next: str


class MeOut(BaseModel):
    user: UserOut
    workspaces: list[MyWorkspaceOut]
    can_create_workspace: bool


class MePatch(BaseModel):
    name: str = Field(min_length=1, max_length=200)


class AuthConfig(BaseModel):
    google_enabled: bool
    mcp_url: str  # what users paste into Claude to connect
    turnstile_site_key: str | None = None  # set when the sign-in form needs a CAPTCHA


def client_ip(request: Request) -> str:
    return request.client.host if request.client else ""


@router.get("/auth/config", response_model=AuthConfig)
async def auth_config():
    mcp_url = f"{get_settings().public_url.rstrip('/')}/mcp"
    return AuthConfig(
        google_enabled=google.enabled(),
        mcp_url=mcp_url,
        turnstile_site_key=get_settings().turnstile_site_key if policy.captcha_enabled() else None,
    )


@router.post("/auth/magic-link", status_code=202)
async def request_magic_link(body: MagicLinkIn, request: Request, session: SessionDep) -> dict:
    """Email a sign-in link. Always 202 (doesn't reveal whether the account exists)."""
    ip = client_ip(request)
    if not await policy.verify_captcha(body.captcha_token, ip):
        raise Forbidden("Please complete the check and try again")
    await auth.request_magic_link(session, body.email, next_path=body.next, ip=ip)
    return {"status": "sent"}


@router.post("/auth/magic-link/verify", response_model=VerifyOut)
async def verify_magic_link(
    body: VerifyIn, request: Request, response: Response, session: SessionDep
):
    user, next_path = await auth.verify_magic_link(session, body.token)
    token = await auth.create_session(
        session, user, user_agent=request.headers.get("user-agent", ""), ip=client_ip(request)
    )
    await session.commit()
    response.set_cookie(value=token, **auth.cookie_params())
    return VerifyOut(next=next_path)


@router.post("/auth/logout", status_code=204)
async def logout(request: Request, session: SessionDep):
    await auth.delete_session(session, request.cookies.get(auth.SESSION_COOKIE))
    await session.commit()
    response = Response(status_code=204)
    response.delete_cookie(auth.SESSION_COOKIE, path="/")
    return response


@router.get("/me", response_model=MeOut)
async def me(user: CurrentUser, session: SessionDep):
    # Invitations sent while you're signed in take effect without signing in again.
    if await workspaces.accept_pending_invites(session, user):
        await session.commit()
    rows = await workspaces.list_my_workspaces(session, user)
    return MeOut(
        user=UserOut.model_validate(user),
        workspaces=[_mine(w, r) for w, r in rows],
        can_create_workspace=policy.may_create_workspace(user),
    )


@router.patch("/me", response_model=UserOut)
async def update_me(body: MePatch, user: CurrentUser, session: SessionDep):
    user.name = body.name.strip()
    await session.commit()
    return user


# ------------------------------------------------------------------ Google


@router.get("/auth/google/start")
async def google_start(next: str | None = None):
    if not google.enabled():
        raise NotFound("Google sign-in is not configured")
    url, state_cookie = google.start(auth.safe_next(next))
    response = RedirectResponse(url, status_code=302)
    response.set_cookie(
        google.STATE_COOKIE,
        state_cookie,
        max_age=google.STATE_TTL,
        httponly=True,
        samesite="lax",
        secure=get_settings().public_url.startswith("https://"),
        path="/api/auth/google",
    )
    return response


@router.get("/auth/google/callback")
async def google_callback(
    request: Request,
    session: SessionDep,
    code: str | None = None,
    state: str | None = None,
    error: str | None = None,
):
    web = get_settings().web_url
    if error or not code:
        return RedirectResponse(f"{web}/login?error=google_cancelled", status_code=302)
    try:
        claims, next_path = await google.complete(
            code, state or "", request.cookies.get(google.STATE_COOKIE)
        )
    except Unauthenticated:
        return RedirectResponse(f"{web}/login?error=google_failed", status_code=302)
    if not await policy.may_sign_in(session, claims["email"]):
        return RedirectResponse(f"{web}/login?error=not_invited", status_code=302)
    user = await auth.find_or_create_user(session, claims["email"], claims.get("name", ""))
    if claims.get("picture") and not user.avatar_url:
        user.avatar_url = claims["picture"]
    token = await auth.create_session(
        session, user, user_agent=request.headers.get("user-agent", ""), ip=client_ip(request)
    )
    await session.commit()
    response = RedirectResponse(f"{web}{next_path}", status_code=302)
    response.set_cookie(value=token, **auth.cookie_params())
    response.delete_cookie(google.STATE_COOKIE, path="/api/auth/google")
    return response
