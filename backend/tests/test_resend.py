import base64
import hashlib
import hmac
import json
import time

import httpx
import pytest
from sqlalchemy import select

from app.email.provider import set_provider
from app.email.resend import ResendProvider, verify_svix_signature
from app.email.samples import sample_raw_email
from app.email.types import Address, Attachment, OutboundEmail
from app.models import Message
from tests.factories import make_mailbox, make_user, make_workspace

SECRET = "whsec_" + base64.b64encode(b"test-secret-bytes").decode()


def sign(body: bytes, *, msg_id="msg_1", ts: int | None = None, secret=SECRET) -> dict:
    ts = int(time.time()) if ts is None else ts
    key = base64.b64decode(secret.removeprefix("whsec_"))
    sig = base64.b64encode(
        hmac.new(key, f"{msg_id}.{ts}.".encode() + body, hashlib.sha256).digest()
    ).decode()
    return {"svix-id": msg_id, "svix-timestamp": str(ts), "svix-signature": f"v1,{sig}"}


# ---- signatures ----


def test_svix_reference_vector():
    # Published example from Svix's "verifying payloads manually" docs.
    headers = {
        "svix-id": "msg_loFOjxBNrRLzqYUf",
        "svix-timestamp": "1731705121",
        "svix-signature": "v1,rAvfW3dJ/X/qxhsaXPOyyCGmRKsaKWcsNccKXlIktD0=",
    }
    body = b'{"event_type":"ping","data":{"success":true}}'
    secret = "whsec_plJ3nmyCDGBKInavdOK15jsl"
    assert verify_svix_signature(secret, headers, body, now=1731705121)
    assert not verify_svix_signature(secret, headers, body + b" ", now=1731705121)
    assert not verify_svix_signature(secret, headers, body)  # far outside the tolerance


def test_signature_accepts_any_listed_v1_and_rejects_bad_input():
    body = b'{"a":1}'
    h = sign(body)
    h["svix-signature"] = "v1,bogus " + h["svix-signature"]
    assert verify_svix_signature(SECRET, h, body)
    assert not verify_svix_signature("", h, body)
    assert not verify_svix_signature(SECRET, sign(body, secret="whsec_b3RoZXI="), body)
    assert not verify_svix_signature(SECRET, sign(body, ts=int(time.time()) - 600), body)
    assert not verify_svix_signature(SECRET, {**h, "svix-timestamp": "x"}, body)
    assert not verify_svix_signature(SECRET, {}, body)


# ---- sending ----


def make_provider(handler) -> ResendProvider:
    return ResendProvider("re_test", SECRET, transport=httpx.MockTransport(handler))


async def test_send_posts_threading_headers_and_attachments():
    seen = {}

    def handler(request: httpx.Request):
        seen["request"] = request
        return httpx.Response(200, json={"id": "resend-123"})

    email = OutboundEmail(
        from_=Address("support@acme.test", 'Acme "Support"'),
        to=[Address("jo@example.com", "Jo")],
        cc=[Address("cc@example.com")],
        reply_to=Address("reply+abc@in.example.test", "Acme"),
        subject="Re: Help",
        text="Hi",
        html="<p>Hi</p>",
        message_id="<m1@acme.test>",
        in_reply_to="<c1@example.com>",
        references=["<c0@example.com>", "<c1@example.com>"],
        attachments=[Attachment("a.txt", "text/plain", b"hello", content_id="cid1")],
    )
    assert await make_provider(handler).send(email) == "resend-123"

    req = seen["request"]
    assert req.url == "https://api.resend.com/emails"
    assert req.headers["authorization"] == "Bearer re_test"
    assert req.headers["idempotency-key"] == "<m1@acme.test>"
    body = json.loads(req.content)
    assert body["from"] == '"Acme \\"Support\\"" <support@acme.test>'
    assert body["to"] == ['"Jo" <jo@example.com>']
    assert body["cc"] == ["cc@example.com"]
    assert body["reply_to"] == '"Acme" <reply+abc@in.example.test>'
    assert body["headers"] == {
        "Message-ID": "<m1@acme.test>",
        "In-Reply-To": "<c1@example.com>",
        "References": "<c0@example.com> <c1@example.com>",
    }
    assert body["attachments"] == [
        {
            "filename": "a.txt",
            "content": base64.b64encode(b"hello").decode(),
            "content_type": "text/plain",
            "content_id": "cid1",
        }
    ]


async def test_send_raises_with_provider_message():
    provider = make_provider(
        lambda r: httpx.Response(422, json={"message": "Invalid `from` field."})
    )
    email = OutboundEmail(Address("a@b.test"), [Address("c@d.test")], "s", "t")
    with pytest.raises(RuntimeError, match="Resend 422: Invalid `from` field"):
        await provider.send(email)


def test_missing_api_key_is_a_clear_error():
    with pytest.raises(RuntimeError, match="RESEND_API_KEY"):
        ResendProvider("")


# ---- receiving ----


def received(email_id="e-1", type_="email.received") -> dict:
    return {
        "type": type_,
        "created_at": "2026-12-05T10:00:00Z",
        "data": {"email_id": email_id, "to": ["x@in.example.test"], "attachments": []},
    }


def receiving_api(*, to: str, raw: str | None, extra: dict | None = None):
    """A fake Resend Receiving API. Records requests so tests can check auth headers."""
    calls: list[httpx.Request] = []

    def handler(request: httpx.Request):
        calls.append(request)
        url = str(request.url)
        if url.startswith("https://api.resend.com/emails/receiving/e-1/attachments"):
            return httpx.Response(
                200,
                json={
                    "object": "list",
                    "has_more": False,
                    "data": [
                        {
                            "id": "att-1",
                            "filename": "photo.png",
                            "content_type": "image/png",
                            "content_id": "img001",
                            "download_url": "https://cdn.example/att-1?sig=1",
                        }
                    ],
                },
            )
        if url.startswith("https://api.resend.com/emails/receiving/e-1"):
            assert request.url.params["html_format"] == "cid"
            return httpx.Response(
                200,
                json={
                    "object": "email",
                    "id": "e-1",
                    "to": ["support@acme.test"],
                    "received_for": [to],
                    "raw": {"download_url": "https://cdn.example/raw?sig=1"} if raw else None,
                    **(extra or {}),
                },
            )
        if url == "https://cdn.example/raw?sig=1":
            return httpx.Response(200, content=raw.encode())
        if url == "https://cdn.example/att-1?sig=1":
            return httpx.Response(200, content=b"PNG")
        return httpx.Response(404)

    return handler, calls


async def test_parse_inbound_uses_raw_source_and_never_sends_key_to_download_host():
    raw = sample_raw_email(
        to="support@acme.test", message_id="<r1@example.com>", in_reply_to="<m0@acme.test>"
    )
    handler, calls = receiving_api(to="x@in.example.test", raw=raw)
    email = await make_provider(handler).parse_inbound(received())

    assert email.message_id == "<r1@example.com>"
    assert email.in_reply_to == "<m0@acme.test>"
    assert email.recipients[0] == "x@in.example.test"
    assert "x@in.example.test" in email.all_recipients
    downloads = [c for c in calls if c.url.host == "cdn.example"]
    assert downloads and all("authorization" not in c.headers for c in downloads)


async def test_parse_inbound_falls_back_to_json_when_no_raw_source():
    handler, _ = receiving_api(
        to="x@in.example.test",
        raw=None,
        extra={
            "from": "jo@example.com",
            "cc": ["Al <al@example.com>"],
            "subject": " Wheel question ",
            "text": "Hello",
            "html": '<p>Hello <img src="cid:img001"></p>',
            "message_id": "<j1@example.com>",
            "headers": {
                "From": "Jo Lee <jo@example.com>",
                "In-Reply-To": "<m0@acme.test>",
                "References": "<a@x> <m0@acme.test>",
                "X-Mailer": "Test",
            },
            "attachments": [{"id": "att-1"}],
        },
    )
    email = await make_provider(handler).parse_inbound(received())

    assert email.from_ == Address("jo@example.com", "Jo Lee")
    assert email.cc == [Address("al@example.com", "Al")]
    assert email.subject == "Wheel question"
    assert email.message_id == "<j1@example.com>"
    assert email.in_reply_to == "<m0@acme.test>"
    assert email.references == ["<a@x>", "<m0@acme.test>"]
    assert email.headers == {"x-mailer": "Test"}
    [att] = email.attachments
    assert (att.filename, att.content_type, att.data, att.content_id) == (
        "photo.png",
        "image/png",
        b"PNG",
        "img001",
    )


# ---- webhook endpoint ----


async def test_webhook_verifies_ignores_dedupes_and_ingests(client, db):
    owner = await make_user(db)
    ws = await make_workspace(db, slug="acme", owner=owner)
    mb = await make_mailbox(db, ws)
    raw = sample_raw_email(to="support@acme.test", message_id="<w1@example.com>")
    handler, _ = receiving_api(to=mb.inbound_address, raw=raw)
    set_provider(make_provider(handler))

    body = json.dumps(received()).encode()
    r = await client.post("/api/inbound/resend", content=body)
    assert r.status_code == 403
    r = await client.post(
        "/api/inbound/resend", content=body, headers=sign(body, secret="whsec_b3RoZXI=")
    )
    assert r.status_code == 403

    other = json.dumps(received(type_="email.delivered")).encode()
    r = await client.post("/api/inbound/resend", content=other, headers=sign(other))
    assert r.json() == {"ignored": True}

    r = await client.post("/api/inbound/resend", content=body, headers=sign(body))
    assert r.status_code == 200, r.text
    assert r.json()["created_conversation"] is True
    r = await client.post("/api/inbound/resend", content=body, headers=sign(body))
    assert r.json()["duplicate_event"] is True

    count = (
        (await db.execute(select(Message).where(Message.message_id_header == "<w1@example.com>")))
        .scalars()
        .all()
    )
    assert len(count) == 1

    # The local dev endpoint stays available alongside, and unknown providers 404.
    assert (await client.post("/api/inbound/postmark", json={})).status_code == 404
