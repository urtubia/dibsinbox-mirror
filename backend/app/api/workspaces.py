import uuid
from datetime import datetime

from fastapi import APIRouter, Response
from pydantic import BaseModel, EmailStr, Field

from app.api.deps import CtxDep, CurrentUser, SessionDep
from app.api.schemas import ORM
from app.models import Role
from app.services import mailboxes, workspaces

router = APIRouter(tags=["workspaces"])


# ------------------------------------------------------------------ schemas


class WorkspaceOut(ORM):
    id: uuid.UUID
    name: str
    slug: str
    mcp_send_enabled: bool


class MyWorkspaceOut(WorkspaceOut):
    role: Role


class WorkspaceCreate(BaseModel):
    name: str = Field(min_length=1, max_length=200)


class WorkspaceUpdate(BaseModel):
    name: str | None = Field(default=None, max_length=200)
    mcp_send_enabled: bool | None = None


class UserOut(ORM):
    id: uuid.UUID
    email: str
    name: str
    avatar_url: str | None


class MemberOut(ORM):
    user: UserOut
    role: Role
    created_at: datetime


class RoleUpdate(BaseModel):
    role: Role


class InviteIn(BaseModel):
    email: EmailStr
    role: Role = Role.member


class InviteOut(ORM):
    id: uuid.UUID
    email: str
    role: Role
    created_at: datetime


class MailboxOut(ORM):
    id: uuid.UUID
    name: str
    inbound_address: str
    from_name: str
    from_address: str
    signature: str
    sending_domain_verified: bool


class MailboxCreate(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    from_address: EmailStr
    from_name: str = ""
    signature: str = ""


class MailboxUpdate(BaseModel):
    name: str | None = None
    from_address: EmailStr | None = None
    from_name: str | None = None
    signature: str | None = None


# ------------------------------------------------------------------ workspaces


def _mine(ws, role: Role) -> MyWorkspaceOut:
    return MyWorkspaceOut(**WorkspaceOut.model_validate(ws).model_dump(), role=role)


@router.get("/workspaces", response_model=list[MyWorkspaceOut])
async def my_workspaces(session: SessionDep, user: CurrentUser):
    rows = await workspaces.list_my_workspaces(session, user)
    return [_mine(ws, r) for ws, r in rows]


@router.post("/workspaces", response_model=MyWorkspaceOut, status_code=201)
async def create_workspace(body: WorkspaceCreate, session: SessionDep, user: CurrentUser):
    ws = await workspaces.create_workspace(session, user, body.name)
    await session.commit()
    return _mine(ws, Role.owner)


@router.get("/w/{workspace_id}", response_model=MyWorkspaceOut)
async def get_workspace(ctx: CtxDep):
    ws = await workspaces.get_workspace(ctx)
    return _mine(ws, ctx.actor.role)


@router.patch("/w/{workspace_id}", response_model=MyWorkspaceOut)
async def update_workspace(body: WorkspaceUpdate, ctx: CtxDep):
    ws = await workspaces.update_workspace(
        ctx, name=body.name, mcp_send_enabled=body.mcp_send_enabled
    )
    await ctx.commit()
    return _mine(ws, ctx.actor.role)


# ------------------------------------------------------------------ members


@router.get("/w/{workspace_id}/members", response_model=list[MemberOut])
async def list_members(ctx: CtxDep):
    return await workspaces.list_members(ctx)


@router.patch("/w/{workspace_id}/members/{user_id}", response_model=MemberOut)
async def change_role(user_id: uuid.UUID, body: RoleUpdate, ctx: CtxDep):
    m = await workspaces.change_role(ctx, user_id, body.role)
    await ctx.commit()
    return m


@router.delete("/w/{workspace_id}/members/{user_id}", status_code=204)
async def remove_member(user_id: uuid.UUID, ctx: CtxDep):
    await workspaces.remove_member(ctx, user_id)
    await ctx.commit()
    return Response(status_code=204)


@router.get("/w/{workspace_id}/invites", response_model=list[InviteOut])
async def list_invites(ctx: CtxDep):
    return await workspaces.list_invites(ctx)


@router.post("/w/{workspace_id}/invites", response_model=InviteOut, status_code=201)
async def invite(body: InviteIn, ctx: CtxDep):
    inv = await workspaces.invite(ctx, body.email, body.role)
    await ctx.commit()
    return inv


@router.delete("/w/{workspace_id}/invites/{invite_id}", status_code=204)
async def revoke_invite(invite_id: uuid.UUID, ctx: CtxDep):
    await workspaces.revoke_invite(ctx, invite_id)
    await ctx.commit()
    return Response(status_code=204)


# ------------------------------------------------------------------ mailboxes


@router.get("/w/{workspace_id}/mailboxes", response_model=list[MailboxOut])
async def list_mailboxes(ctx: CtxDep):
    return await mailboxes.list_mailboxes(ctx)


@router.post("/w/{workspace_id}/mailboxes", response_model=MailboxOut, status_code=201)
async def create_mailbox(body: MailboxCreate, ctx: CtxDep):
    mb = await mailboxes.create_mailbox(ctx, **body.model_dump())
    await ctx.commit()
    return mb


@router.get("/w/{workspace_id}/mailboxes/{mailbox_id}", response_model=MailboxOut)
async def get_mailbox(mailbox_id: uuid.UUID, ctx: CtxDep):
    return await mailboxes.get_mailbox(ctx, mailbox_id)


@router.patch("/w/{workspace_id}/mailboxes/{mailbox_id}", response_model=MailboxOut)
async def update_mailbox(mailbox_id: uuid.UUID, body: MailboxUpdate, ctx: CtxDep):
    mb = await mailboxes.update_mailbox(ctx, mailbox_id, **body.model_dump(exclude_unset=True))
    await ctx.commit()
    return mb


@router.delete("/w/{workspace_id}/mailboxes/{mailbox_id}", status_code=204)
async def delete_mailbox(mailbox_id: uuid.UUID, ctx: CtxDep):
    await mailboxes.delete_mailbox(ctx, mailbox_id)
    await ctx.commit()
    return Response(status_code=204)
