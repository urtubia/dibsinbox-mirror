"""Small helpers to create test data."""

import uuid

from app.models import ActorKind, Mailbox, Membership, Role, User, Workspace
from app.services.context import ALL_SCOPES, Actor, Ctx


async def make_user(db, email: str = "maya@acme.test", name: str = "Maya") -> User:
    user = User(email=email, name=name)
    db.add(user)
    await db.flush()
    return user


async def make_workspace(db, slug: str | None = None, owner: User | None = None) -> Workspace:
    slug = slug or f"ws-{uuid.uuid4().hex[:8]}"
    ws = Workspace(name=slug.title(), slug=slug)
    db.add(ws)
    await db.flush()
    if owner is not None:
        db.add(Membership(user_id=owner.id, workspace_id=ws.id, role=Role.owner))
        await db.flush()
    return ws


async def add_member(db, ws: Workspace, user: User, role: Role = Role.member) -> Membership:
    m = Membership(user_id=user.id, workspace_id=ws.id, role=role)
    db.add(m)
    await db.flush()
    return m


async def make_mailbox(db, ws: Workspace, name: str = "Support") -> Mailbox:
    mb = Mailbox(
        workspace_id=ws.id,
        name=name,
        inbound_address=f"{ws.slug}-{name.lower()}@in.dibsinbox.localhost",
        from_name=f"{ws.name} {name}",
        from_address=f"{name.lower()}@{ws.slug}.test",
    )
    db.add(mb)
    await db.flush()
    return mb


def ctx_for(
    db,
    ws: Workspace,
    user: User | None,
    role: Role = Role.owner,
    kind: ActorKind = ActorKind.user,
    scopes=ALL_SCOPES,
    oauth_client_id: str | None = None,
) -> Ctx:
    return Ctx(
        session=db,
        actor=Actor(
            user_id=user.id if user else None,
            workspace_id=ws.id,
            kind=kind,
            role=role,
            scopes=frozenset(scopes),
            oauth_client_id=oauth_client_id,
        ),
    )


async def deliver_email(db, mailbox: Mailbox, **kw):
    """Run a sample email through the real inbound pipeline; returns IngestResult."""
    from app.email.local import LocalProvider
    from app.email.samples import sample_raw_email
    from app.services import inbound

    kw.setdefault("message_id", f"<{uuid.uuid4().hex}@example.com>")
    raw = sample_raw_email(to=mailbox.inbound_address, **kw)
    provider = LocalProvider()
    payload = {"raw": raw, "recipients": [mailbox.inbound_address]}
    event_id, _ = await inbound.store_event(
        db, provider.name, provider.dedupe_key(payload), payload
    )
    return await inbound.process_event(db, event_id, provider)
