import pytest

from app.models import ActorKind, ConversationStatus, MessageState, Role
from app.services import messages
from app.services.errors import Conflict, Forbidden, Invalid
from app.services.threading import parse_reply_address
from tests.factories import (
    add_member,
    ctx_for,
    deliver_email,
    make_mailbox,
    make_user,
    make_workspace,
)

MAYA = {"X-Dev-User": "maya@acme.test"}


@pytest.fixture
async def world(db):
    maya = await make_user(db, "maya@acme.test", "Maya")
    sam = await make_user(db, "sam@acme.test", "Sam")
    ws = await make_workspace(db, slug="acme", owner=maya)
    await add_member(db, ws, sam)
    mb = await make_mailbox(db, ws)
    mb.signature = "Acme Support\nhttps://acme.test"
    first = await deliver_email(db, mb, message_id="<cust-1@example.com>", subject="Broken widget")
    return dict(maya=maya, sam=sam, ws=ws, mb=mb, conv=first.conversation)


def base(world):
    return f"/api/w/{world['ws'].id}"


async def test_note_is_internal(client, world, outbox):
    r = await client.post(
        f"{base(world)}/conversations/1/notes", json={"body_text": "Checking stock"}, headers=MAYA
    )
    assert r.status_code == 201, r.text
    note = r.json()
    assert note["kind"] == "note" and note["state"] == "sent" and note["via"] == "web"
    assert note["body_html"] == "<p>Checking stock</p>"
    assert outbox.sent == []


async def test_draft_autosave_upserts_single_draft(client, world):
    url = f"{base(world)}/conversations/1/draft"
    r1 = await client.put(url, json={"body_html": "<p>Hi Casey,</p>"}, headers=MAYA)
    r2 = await client.put(url, json={"body_html": "<p>Hi Casey, sorry!</p>"}, headers=MAYA)
    assert r1.json()["id"] == r2.json()["id"]
    d = r2.json()
    assert d["state"] == "draft"
    assert d["subject"] == "Re: Broken widget"
    assert d["to"] == [{"email": "customer@example.com", "name": "Casey Customer"}]
    assert d["body_text"] == "Hi Casey, sorry!"


async def test_html_is_sanitized(db, world):
    ctx = ctx_for(db, world["ws"], world["maya"])
    draft = await messages.save_draft(
        ctx,
        1,
        body_html='<p onclick="x()">Hi<script>alert(1)</script> <a href="javascript:x">l</a></p>',
    )
    assert "script" not in draft.body_html and "onclick" not in draft.body_html
    assert "javascript" not in draft.body_html


async def test_reply_sends_with_threading_signature_and_claims(client, world, outbox):
    r = await client.post(
        f"{base(world)}/conversations/1/replies",
        json={"body_html": "<p>We're on it!</p>", "status_after": "pending"},
        headers=MAYA,
    )
    assert r.status_code == 201, r.text
    msg = r.json()
    assert msg["state"] == "sent" and msg["sent_at"]
    assert msg["from"] == {"email": "support@acme.test", "name": "Acme Support"}

    [email] = outbox.sent
    assert email.to[0].email == "customer@example.com"
    assert email.subject == "Re: Broken widget"
    assert email.in_reply_to == "<cust-1@example.com>"
    assert email.references == ["<cust-1@example.com>"]
    assert email.message_id == msg["message_id_header"]
    assert parse_reply_address(email.reply_to.email) == world["conv"].id
    assert email.text.endswith("Acme Support\nhttps://acme.test")
    assert "We're on it!" in email.html

    conv = (await client.get(f"{base(world)}/conversations/1", headers=MAYA)).json()
    assert conv["status"] == "pending"
    assert conv["assignee"]["name"] == "Maya"  # replying assigned it
    assert conv["preview"] == "We're on it!"
    actions = [a["action"] for a in conv["activity"]]
    assert actions[-4:] == [
        "draft.created",
        "reply.sent",
        "conversation.assigned",
        "conversation.status_changed",
    ]


async def test_customer_reply_threads_onto_our_reply(db, world, outbox):
    ctx = ctx_for(db, world["ws"], world["maya"])
    sent = await messages.reply(ctx, 1, body_text="Try restarting it")
    again = await deliver_email(
        db, world["mb"], in_reply_to=sent.message_id_header, subject="Re: Broken widget"
    )
    assert again.conversation.id == world["conv"].id


async def test_failed_send_is_recorded_and_retryable(client, world, outbox):
    outbox.fail_with = RuntimeError("provider down")
    r = await client.post(
        f"{base(world)}/conversations/1/replies", json={"body_text": "Hello"}, headers=MAYA
    )
    msg = r.json()
    assert msg["state"] == "failed" and "provider down" in msg["error"]
    assert outbox.sent == []

    outbox.fail_with = None
    r = await client.post(f"{base(world)}/messages/{msg['id']}/send", headers=MAYA)
    assert r.json()["state"] == "sent" and r.json()["error"] is None
    assert len(outbox.sent) == 1

    r = await client.post(f"{base(world)}/messages/{msg['id']}/send", headers=MAYA)
    assert r.status_code == 409  # can't send twice


async def test_send_requires_send_scope_but_drafts_dont(db, world, outbox):
    agent = ctx_for(
        db,
        world["ws"],
        world["maya"],
        role=Role.member,
        kind=ActorKind.agent,
        scopes={"inbox:read", "inbox:write"},
        oauth_client_id="https://claude.ai/oauth/claude-client",
    )
    draft = await messages.save_draft(agent, 1, body_text="Suggested reply from Claude")
    assert draft.via.value == "mcp" and draft.oauth_client_id.startswith("https://claude.ai")
    with pytest.raises(Forbidden):
        await messages.send(agent, draft.id)
    # A human reviews and sends Claude's draft.
    human = ctx_for(db, world["ws"], world["maya"])
    sent = await messages.send(human, draft.id)
    assert sent.state is MessageState.sent and sent.via.value == "web"
    assert len(outbox.sent) == 1


async def test_delete_draft_keeps_uploads(db, world):
    from app.services import attachments

    ctx = ctx_for(db, world["ws"], world["maya"])
    up = await attachments.upload(ctx, filename="a.txt", content_type="text/plain", data=b"A")
    draft = await messages.save_draft(ctx, 1, body_text="x", attachment_ids=[up.id])
    await messages.delete_draft(ctx, draft.id)
    await db.refresh(up)
    assert up.message_id is None
    with pytest.raises(Conflict):
        note = await messages.add_note(ctx, 1, body_text="n")
        await messages.delete_draft(ctx, note.id)


async def test_validation(db, world):
    ctx = ctx_for(db, world["ws"], world["maya"])
    with pytest.raises(Invalid):
        await messages.add_note(ctx, 1, body_html="   ")
    with pytest.raises(Invalid):
        await messages.save_draft(ctx, 1, body_text="x", to=[{"email": "nope"}])


async def test_send_and_close(db, world, outbox):
    ctx = ctx_for(db, world["ws"], world["maya"])
    await messages.reply(ctx, 1, body_text="Fixed!", status_after=ConversationStatus.closed)
    await db.refresh(world["conv"])
    assert world["conv"].status is ConversationStatus.closed
