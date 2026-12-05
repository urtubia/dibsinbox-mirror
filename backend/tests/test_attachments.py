import uuid

import pytest
from sqlalchemy import select

from app.email.local import LocalProvider
from app.email.samples import sample_raw_email
from app.email.types import Attachment as EmailAttachment
from app.models import Activity, Attachment, Message, MessageKind, MessageState, Via
from app.services import attachments, inbound
from app.services.attachments import safe_filename
from app.services.errors import Conflict, NotFound
from tests.factories import ctx_for, make_mailbox, make_user, make_workspace

H = {"X-Dev-User": "maya@acme.test"}


async def setup(db):
    maya = await make_user(db)
    ws = await make_workspace(db, slug="acme", owner=maya)
    return maya, ws, await make_mailbox(db, ws)


async def deliver(db, raw, to):
    p = LocalProvider()
    payload = {"raw": raw, "recipients": [to]}
    event_id, _ = await inbound.store_event(db, p.name, p.dedupe_key(payload), payload)
    return await inbound.process_event(db, event_id, p)


def test_safe_filename():
    assert safe_filename("../../etc/passwd") == "passwd"
    assert safe_filename("C:\\Users\\me\\report final.pdf") == "report_final.pdf"
    assert safe_filename("") == "attachment"


async def test_inbound_attachments_are_stored(db, memory_storage):
    maya, ws, mb = await setup(db)
    raw = sample_raw_email(
        to=mb.inbound_address,
        message_id="<att1@x>",
        attachments=[
            EmailAttachment("invoice.pdf", "application/pdf", b"%PDF fake"),
            EmailAttachment("logo.png", "image/png", b"\x89PNG fake", content_id="logo1"),
        ],
    )
    r = await deliver(db, raw, mb.inbound_address)
    rows = (
        await db.execute(select(Attachment).where(Attachment.message_id == r.message.id))
    ).scalars()
    rows = sorted(rows, key=lambda a: a.filename)
    assert [(a.filename, a.content_type, a.size, a.content_id) for a in rows] == [
        ("invoice.pdf", "application/pdf", 9, None),
        ("logo.png", "image/png", 9, "logo1"),
    ]
    assert rows[0].storage_key.startswith(f"{ws.id}/")
    assert memory_storage.objects[rows[0].storage_key][0] == b"%PDF fake"


async def test_oversized_inbound_attachment_is_skipped_with_activity(db, monkeypatch):
    from app.config import get_settings

    monkeypatch.setattr(get_settings(), "max_attachment_bytes", 4)
    maya, ws, mb = await setup(db)
    raw = sample_raw_email(
        to=mb.inbound_address,
        message_id="<big@x>",
        attachments=[EmailAttachment("big.bin", "application/octet-stream", b"0123456789")],
    )
    r = await deliver(db, raw, mb.inbound_address)
    assert r is not None
    assert await db.scalar(select(Attachment.id)) is None
    act = await db.scalar(select(Activity).where(Activity.action == "attachment.skipped"))
    assert act.data["filename"] == "big.bin"


async def test_upload_download_and_workspace_isolation(client, db):
    maya, ws, mb = await setup(db)
    r = await client.post(
        f"/api/w/{ws.id}/attachments",
        headers=H,
        files={"file": ("notes.txt", b"hello", "text/plain")},
    )
    assert r.status_code == 201, r.text
    att = r.json()
    assert att["message_id"] is None and att["size"] == 5

    r = await client.get(f"/api/w/{ws.id}/attachments/{att['id']}", headers=H)
    assert r.status_code == 200 and r.content == b"hello"
    assert r.headers["content-disposition"].startswith("attachment;")
    assert r.headers["content-type"] == "application/octet-stream"
    assert r.headers["x-content-type-options"] == "nosniff"

    other = await make_workspace(db, owner=maya)
    r = await client.get(f"/api/w/{other.id}/attachments/{att['id']}", headers=H)
    assert r.status_code == 404


async def test_images_are_served_inline(client, db):
    maya, ws, mb = await setup(db)
    r = await client.post(
        f"/api/w/{ws.id}/attachments", headers=H, files={"file": ("a.png", b"png", "image/png")}
    )
    r = await client.get(f"/api/w/{ws.id}/attachments/{r.json()['id']}", headers=H)
    assert r.headers["content-type"] == "image/png"
    assert r.headers["content-disposition"].startswith("inline;")


async def test_attach_uploads_to_message_and_load_for_send(db):
    maya, ws, mb = await setup(db)
    ctx = ctx_for(db, ws, maya)
    r = await deliver(
        db, sample_raw_email(to=mb.inbound_address, message_id="<m@x>"), mb.inbound_address
    )
    draft = Message(
        workspace_id=ws.id,
        conversation_id=r.conversation.id,
        kind=MessageKind.reply,
        state=MessageState.draft,
        via=Via.web,
    )
    db.add(draft)
    await db.flush()
    up = await attachments.upload(ctx, filename="a.txt", content_type="text/plain", data=b"A")
    await attachments.attach_uploads(ctx, draft, [up.id])
    payloads = await attachments.load_for_send(ctx, draft)
    assert [(p.filename, p.data) for p in payloads] == [("a.txt", b"A")]

    other_draft = Message(
        workspace_id=ws.id,
        conversation_id=r.conversation.id,
        kind=MessageKind.reply,
        state=MessageState.draft,
        via=Via.web,
    )
    db.add(other_draft)
    await db.flush()
    with pytest.raises(Conflict):
        await attachments.attach_uploads(ctx, other_draft, [up.id])
    with pytest.raises(NotFound):
        await attachments.attach_uploads(ctx, other_draft, [uuid.uuid4()])
