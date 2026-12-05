from fastapi import APIRouter, Request, Response
from pydantic import BaseModel, EmailStr, Field

from app.api.deps import CurrentUser, SessionDep
from app.api.workspaces import MyWorkspaceOut, UserOut, _mine
from app.auth import service as auth
from app.config import get_settings
from app.services import workspaces

router = APIRouter(tags=["auth"])


class MagicLinkIn(BaseModel):
    email: EmailStr
    next: str | None = None


class VerifyIn(BaseModel):
    token: str = Field(min_length=10, max_length=200)


class VerifyOut(BaseModel):
    next: str


class MeOut(BaseModel):
    user: UserOut
    workspaces: list[MyWorkspaceOut]


class MePatch(BaseModel):
    name: str = Field(min_length=1, max_length=200)


class AuthConfig(BaseModel):
    google_enabled: bool


def client_ip(request: Request) -> str:
    return request.client.host if request.client else ""


@router.get("/auth/config", response_model=AuthConfig)
async def auth_config():
    s = get_settings()
    return AuthConfig(google_enabled=bool(s.google_client_id and s.google_client_secret))


@router.post("/auth/magic-link", status_code=202)
async def request_magic_link(body: MagicLinkIn, request: Request, session: SessionDep) -> dict:
    """Email a sign-in link. Always 202 (doesn't reveal whether the account exists)."""
    await auth.request_magic_link(session, body.email, next_path=body.next, ip=client_ip(request))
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
    rows = await workspaces.list_my_workspaces(session, user)
    return MeOut(user=UserOut.model_validate(user), workspaces=[_mine(w, r) for w, r in rows])


@router.patch("/me", response_model=UserOut)
async def update_me(body: MePatch, user: CurrentUser, session: SessionDep):
    user.name = body.name.strip()
    await session.commit()
    return user
