from sqlalchemy import func, select

from app.email.local import LocalProvider
from app.email.samples import sample_raw_email
from app.models import (
    Activity,
    Contact,
    Conversation,
    ConversationStatus,
    InboundEvent,
    Message,
    MessageKind,
)
from app.services import inbound
from tests.factories import make_mailbox, make_user, make_workspace


async def setup(db):
    owner = await make_user(db)
    ws = await make_workspace(db, slug="acme", owner=owner)
    mb = await make_mailbox(db, ws)
    return ws, mb


async def deliver(db, raw: str, to: str):
    provider = LocalProvider()
    payload = {"raw": raw, "recipients": [to]}
    event_id, created = await inbound.store_event(
        db, provider.name, provider.dedupe_key(payload), payload
    )
    result = await inbound.process_event(db, event_id, provider)
    return event_id, created, result


async def test_new_email_creates_conversation_contact_message_and_activity(db):
    ws, mb = await setup(db)
    raw = sample_raw_email(to=mb.inbound_address, message_id="<a1@example.com>")
    event_id, created, result = await deliver(db, raw, mb.inbound_address)

    assert created and result.created_conversation
    conv = result.conversation
    assert (conv.number, conv.status, conv.subject) == (
        1,
        ConversationStatus.open,
        "Help with my order",
    )
    assert conv.mailbox_id == mb.id and conv.assignee_id is None
    contact = await db.get(Contact, conv.contact_id)
    assert (contact.email, contact.name) == ("customer@example.com", "Casey Customer")
    msg = result.message
    assert msg.kind is MessageKind.inbound
    assert msg.message_id_header == "<a1@example.com>"
    assert "order #1234" in msg.body_text

    event = await db.get(InboundEvent, event_id)
    assert event.processed_at is not None and event.message_id == msg.id
    actions = (
        await db.execute(select(Activity.action).where(Activity.conversation_id == conv.id))
    ).scalars()
    assert set(actions) == {"conversation.created", "message.received"}


async def test_provider_retry_is_idempotent(db):
    ws, mb = await setup(db)
    raw = sample_raw_email(to=mb.inbound_address, message_id="<dup@example.com>")
    e1, created1, r1 = await deliver(db, raw, mb.inbound_address)
    e2, created2, r2 = await deliver(db, raw, mb.inbound_address)
    assert e1 == e2 and created1 and not created2
    assert r2 is None  # already processed
    count = await db.scalar(select(func.count()).select_from(Message))
    assert count == 1


async def test_same_email_delivered_as_two_events_is_ingested_once(db):
    """E.g. To: one mailbox, Cc: another -> the provider sends two webhook events."""
    ws, mb = await setup(db)
    provider = LocalProvider()
    raw = sample_raw_email(to=mb.inbound_address, message_id="<same@example.com>")
    payload = {"raw": raw, "recipients": [mb.inbound_address]}
    results = []
    for key in ("provider-event-1", "provider-event-2"):
        event_id, created = await inbound.store_event(db, "local", key, payload)
        assert created
        results.append(await inbound.process_event(db, event_id, provider))
    assert results[0].duplicate is False
    assert results[1].duplicate is True
    assert results[1].message.id == results[0].message.id
    assert await db.scalar(select(func.count()).select_from(Message)) == 1


async def test_reply_threads_into_conversation_and_reopens(db):
    ws, mb = await setup(db)
    _, _, first = await deliver(
        db,
        sample_raw_email(to=mb.inbound_address, message_id="<t1@example.com>"),
        mb.inbound_address,
    )
    first.conversation.status = ConversationStatus.closed
    await db.flush()

    reply = sample_raw_email(
        to=mb.inbound_address,
        subject="Re: Help with my order",
        message_id="<t2@example.com>",
        in_reply_to="<t1@example.com>",
    )
    _, _, second = await deliver(db, reply, mb.inbound_address)
    assert second.created_conversation is False
    assert second.conversation.id == first.conversation.id
    assert second.conversation.status is ConversationStatus.open
    assert await db.scalar(select(func.count()).select_from(Conversation)) == 1


async def test_unknown_recipient_records_error_for_replay(db):
    ws, mb = await setup(db)
    raw = sample_raw_email(to="nobody@in.dibsinbox.localhost", message_id="<lost@example.com>")
    event_id, _, result = await deliver(db, raw, "nobody@in.dibsinbox.localhost")
    assert result is None
    event = await db.get(InboundEvent, event_id)
    assert event.processed_at is None
    assert "No mailbox" in event.error
    assert event.attempts == 1

    # Fix the cause (mailbox gets that address) and replay.
    mb.inbound_address = "nobody@in.dibsinbox.localhost"
    await db.flush()
    assert await inbound.pending_event_ids(db) == [event_id]
    result = await inbound.process_event(db, event_id, LocalProvider())
    assert result is not None and result.created_conversation
    assert (await db.get(InboundEvent, event_id)).attempts == 2


async def test_numbers_increment_per_new_conversation(db):
    ws, mb = await setup(db)
    nums = []
    for i in range(3):
        raw = sample_raw_email(to=mb.inbound_address, message_id=f"<n{i}@example.com>")
        _, _, r = await deliver(db, raw, mb.inbound_address)
        nums.append(r.conversation.number)
    assert nums == [1, 2, 3]


async def test_dev_inbound_endpoint_and_webhook(client, db):
    ws, mb = await setup(db)
    r = await client.post(
        "/api/dev/inbound", json={"to": mb.inbound_address, "message_id": "<dev1@example.com>"}
    )
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["created_conversation"] is True and body["conversation_number"] == 1

    raw = sample_raw_email(
        to=mb.inbound_address,
        message_id="<dev2@example.com>",
        in_reply_to="<dev1@example.com>",
    )
    r = await client.post(
        "/api/inbound/local", json={"raw": raw, "recipients": [mb.inbound_address]}
    )
    assert r.status_code == 200
    assert r.json()["created_conversation"] is False
    assert r.json()["conversation_id"] == body["conversation_id"]


async def test_webhook_rejects_unknown_provider(client):
    r = await client.post("/api/inbound/nope", json={})
    assert r.status_code == 404
