import pytest

from app.models import ConversationStatus
from app.services import conversations, messages
from tests.factories import ctx_for, deliver_email, make_mailbox, make_user, make_workspace

MAYA = {"X-Dev-User": "maya@acme.test"}


@pytest.fixture
async def world(db):
    maya = await make_user(db, "maya@acme.test", "Maya")
    ws = await make_workspace(db, slug="acme", owner=maya)
    mb = await make_mailbox(db, ws)
    await deliver_email(db, mb, subject="Refund for broken kettle", text="It leaks water.")
    await deliver_email(
        db,
        mb,
        subject="Shipping question",
        text="When will my parcel arrive?",
        from_email="dana@example.org",
        from_name="Dana Scully",
    )
    await deliver_email(db, mb, subject="Invoice copy", text="Please resend the invoice.")
    return dict(maya=maya, ws=ws, mb=mb)


async def numbers(client, world, params):
    r = await client.get(f"/api/w/{world['ws'].id}/search?{params}", headers=MAYA)
    assert r.status_code == 200, r.text
    return [c["number"] for c in r.json()["items"]]


async def test_matches_subject_body_customer_with_stemming(client, world):
    assert await numbers(client, world, "q=refunds") == [1]  # stemming: refund(s)
    assert await numbers(client, world, "q=leaking") == [1]  # body
    assert await numbers(client, world, "q=scully") == [2]  # customer name
    assert await numbers(client, world, "q=dana@example.org") == [2]  # customer email
    assert await numbers(client, world, 'q="resend the invoice"') == [3]
    assert await numbers(client, world, "q=invoice -resend") == []
    assert await numbers(client, world, "q=nothingmatches") == []


async def test_number_lookup(client, world):
    assert await numbers(client, world, "q=%232") == [2]
    assert await numbers(client, world, "q=3") == [3]


async def test_index_follows_replies_notes_and_subject_changes(db, client, world):
    ctx = ctx_for(db, world["ws"], world["maya"])
    await messages.add_note(ctx, 2, body_text="Escalated to the warehouse team")
    await messages.reply(ctx, 3, body_text="Attached is your duplicate receipt")
    assert await numbers(client, world, "q=warehouse") == [2]
    assert await numbers(client, world, "q=duplicate receipt") == [3]

    # Drafts are not searchable.
    await messages.save_draft(ctx, 1, body_text="secretdraftword")
    assert await numbers(client, world, "q=secretdraftword") == []

    conv = await conversations.resolve(ctx, 1)
    conv.subject = "Kettle replacement"
    await db.flush()
    assert await numbers(client, world, "q=replacement") == [1]


async def test_spam_excluded_by_default_and_closed_included(db, client, world):
    ctx = ctx_for(db, world["ws"], world["maya"])
    await conversations.set_status(ctx, 1, ConversationStatus.spam)
    await conversations.set_status(ctx, 3, ConversationStatus.closed)
    assert await numbers(client, world, "q=kettle") == []
    assert await numbers(client, world, "q=kettle&status=spam") == [1]
    assert await numbers(client, world, "q=invoice") == [3]


async def test_subject_ranks_above_body(db, client, world):
    await deliver_email(db, world["mb"], subject="Hello", text="about the parcel and parcel")
    assert (await numbers(client, world, "q=parcel"))[0] in (2, 4)
    await deliver_email(db, world["mb"], subject="Parcel lost", text="hi")
    assert (await numbers(client, world, "q=parcel"))[0] == 5


async def test_empty_query_rejected(client, world):
    r = await client.get(f"/api/w/{world['ws'].id}/search?q=%20", headers=MAYA)
    assert r.status_code == 422
