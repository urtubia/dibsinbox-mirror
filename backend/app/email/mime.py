"""Build and parse RFC 5322 messages with the standard library."""

import re
from datetime import UTC, datetime
from email import policy
from email.headerregistry import Address as HAddress
from email.message import EmailMessage
from email.parser import BytesParser
from email.utils import format_datetime, getaddresses, make_msgid, parsedate_to_datetime

from app.email.types import Address, Attachment, InboundEmail, OutboundEmail

_MSGID_RE = re.compile(r"<[^<>\s]+>")


def _fmt(addr: Address) -> HAddress:
    username, _, domain = addr.email.partition("@")
    return HAddress(display_name=addr.name or "", username=username, domain=domain)


def new_message_id(domain: str) -> str:
    return make_msgid(domain=domain)


def build_mime(email: OutboundEmail) -> EmailMessage:
    msg = EmailMessage(policy=policy.SMTP)
    msg["From"] = _fmt(email.from_)
    msg["To"] = [_fmt(a) for a in email.to]
    if email.cc:
        msg["Cc"] = [_fmt(a) for a in email.cc]
    if email.reply_to:
        msg["Reply-To"] = _fmt(email.reply_to)
    msg["Subject"] = email.subject
    msg["Message-ID"] = email.message_id or new_message_id(email.from_.email.partition("@")[2])
    if email.in_reply_to:
        msg["In-Reply-To"] = email.in_reply_to
    if email.references:
        msg["References"] = " ".join(email.references)
    msg["Date"] = format_datetime(datetime.now(UTC))
    for k, v in email.headers.items():
        msg[k] = v

    msg.set_content(email.text or "")
    if email.html:
        msg.add_alternative(email.html, subtype="html")
    for att in email.attachments:
        maintype, _, subtype = att.content_type.partition("/")
        msg.add_attachment(
            att.data,
            maintype=maintype or "application",
            subtype=subtype or "octet-stream",
            filename=att.filename,
            cid=att.content_id,
        )
    return msg


def _addresses(values: list[str]) -> list[Address]:
    return [Address(email=e.strip(), name=n.strip()) for n, e in getaddresses(values) if e.strip()]


def parse_message_ids(value: str | None) -> list[str]:
    return _MSGID_RE.findall(value or "")


def parse_mime(raw: bytes, recipients: list[str] | None = None) -> InboundEmail:
    msg: EmailMessage = BytesParser(policy=policy.default).parsebytes(raw)  # type: ignore[assignment]

    text_part = msg.get_body(preferencelist=("plain",))
    html_part = msg.get_body(preferencelist=("html",))
    text = text_part.get_content() if text_part is not None else ""
    html = html_part.get_content() if html_part is not None else ""

    attachments: list[Attachment] = []
    for part in msg.walk():
        if part.is_multipart() or part in (text_part, html_part):
            continue
        disposition = part.get_content_disposition()
        if disposition in ("attachment", "inline") or part.get_filename():
            data = part.get_payload(decode=True) or b""
            cid = part.get("Content-ID")
            attachments.append(
                Attachment(
                    filename=part.get_filename() or "attachment",
                    content_type=part.get_content_type(),
                    data=data,
                    content_id=cid.strip("<>") if cid else None,
                )
            )

    from_list = _addresses(msg.get_all("From", []))
    date = None
    if msg["Date"]:
        try:
            date = parsedate_to_datetime(str(msg["Date"]))
        except (TypeError, ValueError):
            date = None

    in_reply_to = parse_message_ids(str(msg.get("In-Reply-To", "")))
    return InboundEmail(
        from_=from_list[0] if from_list else Address(email="unknown@invalid"),
        to=_addresses(msg.get_all("To", [])),
        cc=_addresses(msg.get_all("Cc", [])),
        subject=str(msg.get("Subject", "")).strip(),
        text=text,
        html=html,
        recipients=[r.lower() for r in (recipients or [])],
        message_id=(parse_message_ids(str(msg.get("Message-ID", ""))) or [None])[0],
        in_reply_to=in_reply_to[0] if in_reply_to else None,
        references=parse_message_ids(str(msg.get("References", ""))),
        date=date,
        attachments=attachments,
        headers={k: str(v) for k, v in msg.items() if k.lower().startswith(("x-", "auto-"))},
    )
