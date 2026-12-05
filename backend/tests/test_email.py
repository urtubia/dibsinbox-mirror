import os
import socket

import pytest

from app.email.local import LocalProvider
from app.email.mime import build_mime, parse_mime
from app.email.samples import sample_raw_email
from app.email.types import Address, Attachment, OutboundEmail


def test_build_and_parse_roundtrip_preserves_threading_and_attachments():
    out = OutboundEmail(
        from_=Address("support@acme.test", "Acme Support"),
        to=[Address("casey@example.com", "Casey")],
        cc=[Address("boss@example.com")],
        reply_to=Address("reply+abc@in.dibsinbox.localhost"),
        subject="Re: Help with my order",
        text="It's on its way!",
        html="<p>It's on its <b>way</b>!</p>",
        message_id="<out-1@acme.test>",
        in_reply_to="<in-1@example.com>",
        references=["<in-0@example.com>", "<in-1@example.com>"],
        attachments=[Attachment("label.pdf", "application/pdf", b"%PDF-1.4 fake")],
    )
    raw = build_mime(out).as_bytes()
    parsed = parse_mime(raw, recipients=["Casey@Example.com"])

    assert parsed.from_ == Address("support@acme.test", "Acme Support")
    assert parsed.to == [Address("casey@example.com", "Casey")]
    assert parsed.cc == [Address("boss@example.com", "")]
    assert parsed.subject == "Re: Help with my order"
    assert parsed.text.strip() == "It's on its way!"
    assert "<b>way</b>" in parsed.html
    assert parsed.message_id == "<out-1@acme.test>"
    assert parsed.in_reply_to == "<in-1@example.com>"
    assert parsed.references == ["<in-0@example.com>", "<in-1@example.com>"]
    assert [(a.filename, a.content_type, a.data) for a in parsed.attachments] == [
        ("label.pdf", "application/pdf", b"%PDF-1.4 fake")
    ]
    assert parsed.all_recipients == ["casey@example.com", "boss@example.com"]


def test_parse_handles_encoded_headers_and_html_only():
    raw = (
        b"From: =?utf-8?q?Jos=C3=A9?= <jose@example.com>\r\n"
        b"To: support@acme.test\r\n"
        b"Subject: =?utf-8?b?wqFIb2xhIQ==?=\r\n"
        b"Message-ID: <x1@example.com>\r\n"
        b"Content-Type: text/html; charset=utf-8\r\n\r\n"
        b"<p>Hola</p>\r\n"
    )
    parsed = parse_mime(raw)
    assert parsed.from_ == Address("jose@example.com", "José")
    assert parsed.subject == "¡Hola!"
    assert parsed.text == ""
    assert "<p>Hola</p>" in parsed.html


async def test_local_provider_dedupe_key_and_parse():
    p = LocalProvider()
    raw = sample_raw_email(message_id="<m-42@example.com>")
    payload = {"raw": raw, "recipients": ["acme-support@in.dibsinbox.localhost"]}
    assert p.dedupe_key(payload) == "local:<m-42@example.com>"
    parsed = await p.parse_inbound(payload)
    assert parsed.subject == "Help with my order"
    assert parsed.recipients == ["acme-support@in.dibsinbox.localhost"]

    no_id = {"raw": "From: a@b.c\r\nSubject: x\r\n\r\nbody"}
    assert p.dedupe_key(no_id).startswith("local:sha256:")


async def test_local_provider_send_uses_smtp(monkeypatch):
    sent = {}

    async def fake_send(msg, **kw):
        sent["msg"], sent["kw"] = msg, kw

    monkeypatch.setattr("app.email.local.aiosmtplib.send", fake_send)
    p = LocalProvider(host="mailpit", port=1025)
    mid = await p.send(
        OutboundEmail(
            from_=Address("support@acme.test"),
            to=[Address("a@example.com")],
            bcc=[Address("hidden@example.com")],
            subject="Hi",
            text="Hello",
            message_id="<fixed@acme.test>",
        )
    )
    assert mid == "<fixed@acme.test>"
    assert sent["kw"]["hostname"] == "mailpit"
    assert sent["kw"]["recipients"] == ["a@example.com", "hidden@example.com"]
    assert "Bcc" not in sent["msg"]


def _mailpit_up() -> bool:
    try:
        socket.create_connection(("localhost", 1025), timeout=0.3).close()
        return True
    except OSError:
        return False


@pytest.mark.skipif(
    not os.environ.get("MAILPIT_TESTS") or not _mailpit_up(), reason="set MAILPIT_TESTS=1"
)
async def test_local_provider_really_sends_to_mailpit():
    p = LocalProvider(host="localhost", port=1025)
    mid = await p.send(
        OutboundEmail(
            from_=Address("support@acme.test", "Acme"),
            to=[Address("casey@example.com")],
            subject="DibsInbox Mailpit smoke test",
            text="hello from tests",
        )
    )
    assert mid.startswith("<")
