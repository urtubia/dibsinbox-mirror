"""FastAPI dependencies: current user and workspace-scoped service context."""

import uuid
from typing import Annotated

from fastapi import Depends, Header, Path, Request
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.service import SESSION_COOKIE, user_for_session
from app.config import get_settings
from app.db import get_session
from app.models import ActorKind, Membership, User
from app.services.context import Actor, Ctx
from app.services.errors import Forbidden, NotFound, Unauthenticated

SessionDep = Annotated[AsyncSession, Depends(get_session)]


async def _dev_user(session: AsyncSession, email: str) -> User:
    """Dev/test only: identify as any email via the ``X-Dev-User`` header (auto-created)."""
    user = (
        await session.execute(select(User).where(func.lower(User.email) == email.lower()))
    ).scalar_one_or_none()
    if user is None:
        user = User(email=email, name=email.split("@")[0].title())
        session.add(user)
        await session.flush()
    return user


SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}


async def get_current_user(
    request: Request,
    session: SessionDep,
    x_dev_user: Annotated[str | None, Header()] = None,
) -> User:
    user = getattr(request.state, "user", None)
    if user is not None:
        return user
    token = request.cookies.get(SESSION_COOKIE)
    if token:
        user = await user_for_session(session, token)
        if user is not None:
            # CSRF defense in depth (on top of SameSite=Lax): cookie-authenticated writes must
            # carry a custom header, which cross-site forms can't set without a CORS preflight.
            if request.method not in SAFE_METHODS and not request.headers.get("x-requested-with"):
                raise Forbidden("Missing X-Requested-With header")
            request.state.user = user
            return user
    if x_dev_user and get_settings().is_dev:
        return await _dev_user(session, x_dev_user)
    raise Unauthenticated("Not signed in")


CurrentUser = Annotated[User, Depends(get_current_user)]


async def get_ctx(
    session: SessionDep,
    user: CurrentUser,
    workspace_id: Annotated[uuid.UUID, Path()],
) -> Ctx:
    """Context for routes under ``/api/w/{workspace_id}/...`` — requires membership."""
    membership = await session.get(Membership, (user.id, workspace_id))
    if membership is None:
        raise NotFound("Workspace not found")
    return Ctx(
        session=session,
        actor=Actor(
            user_id=user.id, workspace_id=workspace_id, kind=ActorKind.user, role=membership.role
        ),
    )


CtxDep = Annotated[Ctx, Depends(get_ctx)]
