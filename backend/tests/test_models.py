import asyncio

import pytest
from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import (
    Contact,
    Conversation,
    ConversationStatus,
    Mailbox,
    Membership,
    Message,
    MessageKind,
    MessageState,
    Role,
    User,
    Via,
    Workspace,
)
from app.services.numbering import next_conversation_number


async def make_workspace(db, slug="acme"):
    ws = Workspace(name="Acme", slug=slug)
    db.add(ws)
    await db.flush()
    return ws


async def test_core_graph_roundtrip(db):
    ws = await make_workspace(db)
    user = User(email="maya@acme.test", name="Maya")
    db.add(user)
    await db.flush()
    db.add(Membership(user_id=user.id, workspace_id=ws.id, role=Role.owner))
    mb = Mailbox(
        workspace_id=ws.id,
        name="Support",
        inbound_address="acme-support@in.dibsinbox.localhost",
        from_address="support@acme.test",
    )
    contact = Contact(workspace_id=ws.id, email="cust@example.com", name="Cust")
    db.add_all([mb, contact])
    await db.flush()
    conv = Conversation(
        workspace_id=ws.id,
        mailbox_id=mb.id,
        number=await next_conversation_number(db, ws.id),
        subject="Help!",
        contact_id=contact.id,
        assignee_id=user.id,
    )
    db.add(conv)
    await db.flush()
    db.add(
        Message(
            workspace_id=ws.id,
            conversation_id=conv.id,
            kind=MessageKind.inbound,
            state=MessageState.received,
            via=Via.email,
            contact_id=contact.id,
            from_={"email": "cust@example.com", "name": "Cust"},
            to=[{"email": "support@acme.test"}],
            body_text="hi",
            message_id_header="<abc@example.com>",
        )
    )
    await db.flush()

    got = (await db.execute(select(Conversation).where(Conversation.id == conv.id))).scalar_one()
    assert got.number == 1
    assert got.status is ConversationStatus.open
    assert got.id.version == 7  # UUIDv7 primary keys


async def test_user_email_unique_case_insensitive(db):
    db.add(User(email="A@x.test"))
    await db.flush()
    db.add(User(email="a@X.test"))
    with pytest.raises(IntegrityError):
        await db.flush()


async def test_enum_values_are_validated(db):
    ws = await make_workspace(db)
    with pytest.raises(IntegrityError):
        await db.execute(
            text("INSERT INTO memberships (user_id, workspace_id, role) VALUES (:u, :w, 'god')"),
            {"u": ws.id, "w": ws.id},
        )


async def test_conversation_numbers_are_sequential_per_workspace(db):
    a = await make_workspace(db, "a")
    b = await make_workspace(db, "b")
    assert [await next_conversation_number(db, a.id) for _ in range(3)] == [1, 2, 3]
    assert await next_conversation_number(db, b.id) == 1


async def test_conversation_numbers_unique_under_concurrency(engine):
    """Real concurrent transactions must never get the same number."""
    async with AsyncSession(engine, expire_on_commit=False) as s:
        ws = Workspace(name="Conc", slug="concurrency-test")
        s.add(ws)
        await s.commit()
        ws_id = ws.id
    try:

        async def allocate():
            async with AsyncSession(engine) as s, s.begin():
                return await next_conversation_number(s, ws_id)

        numbers = await asyncio.gather(*(allocate() for _ in range(20)))
        assert sorted(numbers) == list(range(1, 21))
    finally:
        async with AsyncSession(engine) as s, s.begin():
            await s.execute(text("DELETE FROM workspaces WHERE id = :id"), {"id": ws_id})


async def test_migrations_match_models(engine):
    """Fail if someone changes a model without generating a migration."""
    from alembic.autogenerate import compare_metadata
    from alembic.migration import MigrationContext

    from app.models import Base

    async with engine.connect() as conn:
        diff = await conn.run_sync(
            lambda c: compare_metadata(
                MigrationContext.configure(c, opts={"compare_type": True}), Base.metadata
            )
        )
    assert diff == []
