"""Workspaces, members, roles and invites."""

import re
import uuid

from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth import policy
from app.models import (
    ActorKind,
    Conversation,
    Invite,
    Membership,
    Role,
    User,
    Workspace,
)
from app.services import notifications
from app.services.activity import record_activity
from app.services.context import ROLE_RANK, Actor, Ctx
from app.services.errors import Conflict, Forbidden, Invalid, NotFound


def slugify(value: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", value.lower()).strip("-")
    return slug[:50] or "workspace"


async def _unique_slug(session: AsyncSession, base: str) -> str:
    slug, n = base, 1
    while await session.scalar(select(Workspace.id).where(Workspace.slug == slug)):
        n += 1
        slug = f"{base}-{n}"
    return slug


async def create_workspace(session: AsyncSession, user: User, name: str) -> Workspace:
    name = name.strip()
    if not name:
        raise Invalid("Workspace name is required")
    if not policy.may_create_workspace(user):
        raise Forbidden(
            "You can't create a workspace on this server. Ask your team admin to invite you."
        )
    ws = Workspace(name=name, slug=await _unique_slug(session, slugify(name)))
    session.add(ws)
    await session.flush()
    session.add(Membership(user_id=user.id, workspace_id=ws.id, role=Role.owner))
    ctx = Ctx(session, Actor(user_id=user.id, workspace_id=ws.id, role=Role.owner))
    record_activity(ctx, "workspace.created", name=name)
    await session.flush()
    return ws


async def list_my_workspaces(session: AsyncSession, user: User) -> list[tuple[Workspace, Role]]:
    rows = await session.execute(
        select(Workspace, Membership.role)
        .join(Membership, Membership.workspace_id == Workspace.id)
        .where(Membership.user_id == user.id)
        .order_by(Workspace.name)
    )
    return [(ws, role) for ws, role in rows.all()]


async def get_workspace(ctx: Ctx) -> Workspace:
    ws = await ctx.session.get(Workspace, ctx.workspace_id)
    if ws is None:
        raise NotFound("Workspace not found")
    return ws


async def update_workspace(
    ctx: Ctx, *, name: str | None = None, mcp_send_enabled: bool | None = None
) -> Workspace:
    ctx.require_role(Role.admin)
    ws = await get_workspace(ctx)
    changes = {}
    if name is not None and name.strip() and name.strip() != ws.name:
        changes["name"] = {"from": ws.name, "to": name.strip()}
        ws.name = name.strip()
    if mcp_send_enabled is not None and mcp_send_enabled != ws.mcp_send_enabled:
        changes["mcp_send_enabled"] = {"from": ws.mcp_send_enabled, "to": mcp_send_enabled}
        ws.mcp_send_enabled = mcp_send_enabled
    if changes:
        record_activity(ctx, "workspace.updated", **changes)
        ctx.emit("workspace.updated")
    await ctx.session.flush()
    return ws


# ------------------------------------------------------------------ members


async def list_members(ctx: Ctx) -> list[Membership]:
    rows = await ctx.session.execute(
        select(Membership)
        .join(User, User.id == Membership.user_id)
        .where(Membership.workspace_id == ctx.workspace_id)
        .order_by(func.lower(User.name), User.email)
    )
    return list(rows.scalars())


async def get_member(ctx: Ctx, user_id: uuid.UUID) -> Membership:
    m = await ctx.session.get(Membership, (user_id, ctx.workspace_id))
    if m is None:
        raise NotFound("Member not found")
    return m


async def is_member(ctx: Ctx, user_id: uuid.UUID) -> bool:
    return await ctx.session.get(Membership, (user_id, ctx.workspace_id)) is not None


async def _owner_count(ctx: Ctx) -> int:
    return await ctx.session.scalar(
        select(func.count()).where(
            Membership.workspace_id == ctx.workspace_id, Membership.role == Role.owner
        )
    )


def _check_can_manage(ctx: Ctx, target_role: Role, new_role: Role | None = None) -> None:
    ctx.require_role(Role.admin)
    touches_owner = Role.owner in (target_role, new_role)
    if touches_owner and ctx.actor.role != Role.owner:
        raise Forbidden("Only owners can grant or remove the owner role")
    if ROLE_RANK[target_role] > ROLE_RANK[ctx.actor.role]:
        raise Forbidden("Cannot manage a member with a higher role")


async def change_role(ctx: Ctx, user_id: uuid.UUID, role: Role) -> Membership:
    m = await get_member(ctx, user_id)
    if m.role == role:
        return m
    _check_can_manage(ctx, m.role, role)
    if m.role == Role.owner and await _owner_count(ctx) <= 1:
        raise Conflict("A workspace needs at least one owner")
    record_activity(ctx, "member.role_changed", user_id=user_id, **{"from": m.role, "to": role})
    m.role = role
    ctx.emit("members.updated")
    await ctx.session.flush()
    return m


async def remove_member(ctx: Ctx, user_id: uuid.UUID) -> None:
    m = await get_member(ctx, user_id)
    if user_id != ctx.actor.user_id:  # anyone may leave; removing others needs admin
        _check_can_manage(ctx, m.role)
    if m.role == Role.owner and await _owner_count(ctx) <= 1:
        raise Conflict("A workspace needs at least one owner")
    # Their conversations go back to the unassigned queue.
    released = await ctx.session.execute(
        update(Conversation)
        .where(Conversation.workspace_id == ctx.workspace_id, Conversation.assignee_id == user_id)
        .values(assignee_id=None)
        .returning(Conversation.id)
    )
    for (conv_id,) in released.all():
        record_activity(
            ctx, "conversation.unassigned", conversation_id=conv_id, reason="member_removed"
        )
    await ctx.session.delete(m)
    record_activity(ctx, "member.removed", user_id=user_id)
    ctx.emit("members.updated")
    await ctx.session.flush()


# ------------------------------------------------------------------ invites


async def list_invites(ctx: Ctx) -> list[Invite]:
    rows = await ctx.session.execute(
        select(Invite)
        .where(Invite.workspace_id == ctx.workspace_id, Invite.accepted_at.is_(None))
        .order_by(Invite.created_at)
    )
    return list(rows.scalars())


async def invite(ctx: Ctx, email: str, role: Role = Role.member) -> Invite:
    _check_can_manage(ctx, Role.member, role)
    email = email.strip().lower()
    existing_user = await ctx.session.scalar(select(User).where(func.lower(User.email) == email))
    if existing_user and await is_member(ctx, existing_user.id):
        raise Conflict("Already a member")
    pending = await ctx.session.scalar(
        select(Invite).where(
            Invite.workspace_id == ctx.workspace_id,
            Invite.email == email,
            Invite.accepted_at.is_(None),
        )
    )
    if pending is not None:
        pending.role = role
        inv = pending
    else:
        inv = Invite(
            workspace_id=ctx.workspace_id, email=email, role=role, invited_by_id=ctx.actor.user_id
        )
        ctx.session.add(inv)
    record_activity(ctx, "member.invited", email=email, role=role)
    await ctx.session.flush()

    ws = await get_workspace(ctx)
    inviter = await ctx.session.get(User, ctx.actor.user_id) if ctx.actor.user_id else None
    if await policy.daily_email_cap_reached(ctx.session):
        # The invitation still counts: the person can sign in with this address to join.
        return inv
    ctx.after_commit(lambda: notifications.send_invite(email=email, workspace=ws, inviter=inviter))
    return inv


async def revoke_invite(ctx: Ctx, invite_id: uuid.UUID) -> None:
    ctx.require_role(Role.admin)
    inv = await ctx.get(Invite, invite_id, what="Invite")
    await ctx.session.delete(inv)
    record_activity(ctx, "member.invite_revoked", email=inv.email)
    await ctx.session.flush()


async def accept_pending_invites(session: AsyncSession, user: User) -> list[uuid.UUID]:
    """Called on sign-in: turn pending invites for this email into memberships."""
    from datetime import UTC, datetime

    invites = (
        await session.execute(
            select(Invite).where(
                func.lower(Invite.email) == user.email.lower(), Invite.accepted_at.is_(None)
            )
        )
    ).scalars()
    joined = []
    for inv in invites:
        inv.accepted_at = datetime.now(UTC)
        if await session.get(Membership, (user.id, inv.workspace_id)) is None:
            session.add(Membership(user_id=user.id, workspace_id=inv.workspace_id, role=inv.role))
            ctx = Ctx(
                session,
                Actor(user_id=user.id, workspace_id=inv.workspace_id, kind=ActorKind.user),
            )
            record_activity(ctx, "member.joined", user_id=user.id, via="invite")
            joined.append(inv.workspace_id)
    await session.flush()
    return joined
