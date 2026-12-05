import uuid

from app.email.local import LocalProvider
from app.email.samples import sample_raw_email
from app.models import Message, MessageKind, MessageState, Via
from app.services import inbound
from app.services.threading import (
    html_to_text,
    outbound_threading,
    parse_reply_address,
    reply_address,
    strip_quoted,
)
from tests.factories import make_mailbox, make_user, make_workspace

GMAIL_TEXT = """Thanks, that worked!

Casey

On Tue, Dec 3, 2026 at 10:02 AM Acme Support <support@acme.test>
wrote:

> Hi Casey,
> Try turning it off and on again.
>
"""

OUTLOOK_TEXT = """Still broken, sorry.

________________________________
From: Acme Support <support@acme.test>
Sent: Tuesday, December 3, 2026 10:02 AM
To: Casey <casey@example.com>
Subject: RE: Broken

Try turning it off and on again.
"""

OUTLOOK_ORIGINAL = """Please cancel.

-----Original Message-----
From: Acme
Older stuff
"""

APPLE_SIG = """Sounds good.

Sent from my iPhone

> On Dec 3, 2026, at 10:02, Acme Support <support@acme.test> wrote:
>
> Hello
"""

SIG_TEXT = """Here are the details you asked for.

--
Casey Customer | Example Corp
"""

GMAIL_HTML = """<div dir="ltr">Thanks, <b>that</b> worked!<br><br>Casey</div><br>
<div class="gmail_quote"><div dir="ltr" class="gmail_attr">On Tue ... wrote:<br></div>
<blockquote class="gmail_quote">Hi Casey, try again.</blockquote></div>"""

OUTLOOK_HTML = """<html><head><style>p{color:red}</style></head><body>
<p>Still&nbsp;broken.</p><div id="appendonsend"></div><hr>
<div id="divRplyFwdMsg"><b>From:</b> Acme</div><div>Try again.</div></body></html>"""


def test_strip_gmail_plain():
    assert strip_quoted(GMAIL_TEXT, "") == "Thanks, that worked!\n\nCasey"


def test_strip_outlook_plain():
    assert strip_quoted(OUTLOOK_TEXT, "") == "Still broken, sorry."
    assert strip_quoted(OUTLOOK_ORIGINAL, "") == "Please cancel."


def test_strip_apple_mail_and_mobile_signature():
    assert strip_quoted(APPLE_SIG, "") == "Sounds good."


def test_strip_signature_delimiter():
    assert strip_quoted(SIG_TEXT, "") == "Here are the details you asked for."


def test_strip_html_only_messages():
    assert strip_quoted("", GMAIL_HTML) == "Thanks, that worked!\n\nCasey"
    assert strip_quoted("", OUTLOOK_HTML) == "Still broken."


def test_strip_keeps_message_that_is_only_a_quote_header_lookalike():
    # Nothing before the "On ... wrote:" line -> don't strip everything.
    text = "On Monday the parcel arrived but the customer wrote:\nhello"
    assert strip_quoted(text, "") == text


def test_html_to_text_drops_style_and_keeps_blocks():
    assert html_to_text("<style>x</style><p>a</p><p>b</p>") == "a\n\nb"


def test_reply_address_roundtrip_and_tamper_detection():
    cid = uuid.uuid4()
    addr = reply_address(cid)
    assert addr.startswith("reply+") and len(addr.split("@")[0]) <= 64
    assert parse_reply_address(addr) == cid
    assert parse_reply_address(addr.upper()) == cid
    forged = addr.replace(cid.hex, uuid.uuid4().hex)
    assert parse_reply_address(forged) is None
    assert parse_reply_address(addr.replace("in.dibsinbox", "evil")) is None
    assert parse_reply_address("support@acme.test") is None


async def _setup(db):
    owner = await make_user(db)
    ws = await make_workspace(db, slug="acme", owner=owner)
    return ws, await make_mailbox(db, ws)


async def _deliver(db, raw, recipients):
    provider = LocalProvider()
    payload = {"raw": raw, "recipients": recipients}
    event_id, _ = await inbound.store_event(
        db, provider.name, provider.dedupe_key(payload), payload
    )
    return await inbound.process_event(db, event_id, provider)


async def test_reply_token_threads_when_headers_are_missing(db):
    ws, mb = await _setup(db)
    first = await _deliver(
        db, sample_raw_email(to=mb.inbound_address, message_id="<r1@x>"), [mb.inbound_address]
    )
    token = reply_address(first.conversation.id)
    # Client dropped In-Reply-To/References but replied to our Reply-To token address.
    second = await _deliver(db, sample_raw_email(to=token, message_id="<r2@x>"), [token])
    assert second is not None
    assert second.conversation.id == first.conversation.id
    assert second.created_conversation is False


async def test_inbound_message_stores_stripped_body(db):
    ws, mb = await _setup(db)
    r = await _deliver(
        db,
        sample_raw_email(to=mb.inbound_address, text=GMAIL_TEXT, message_id="<s1@x>"),
        [mb.inbound_address],
    )
    assert r.message.body_stripped == "Thanks, that worked!\n\nCasey"
    assert "Try turning it off" in r.message.body_text


async def test_outbound_threading_answers_latest_message_with_reference_chain(db):
    ws, mb = await _setup(db)
    first = await _deliver(
        db, sample_raw_email(to=mb.inbound_address, message_id="<c1@x>"), [mb.inbound_address]
    )
    conv = first.conversation
    db.add(
        Message(
            workspace_id=ws.id,
            conversation_id=conv.id,
            kind=MessageKind.reply,
            state=MessageState.sent,
            via=Via.web,
            message_id_header="<c2@acme.test>",
            references="<c1@x>",
            in_reply_to="<c1@x>",
        )
    )
    # Internal notes and drafts never become part of the email thread.
    db.add(
        Message(
            workspace_id=ws.id,
            conversation_id=conv.id,
            kind=MessageKind.note,
            state=MessageState.sent,
            via=Via.web,
        )
    )
    await db.flush()
    t = await outbound_threading(db, conv)
    assert t.in_reply_to == "<c2@acme.test>"
    assert t.references == ["<c1@x>", "<c2@acme.test>"]
    assert parse_reply_address(t.reply_to) == conv.id
