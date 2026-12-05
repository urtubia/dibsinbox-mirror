"""Email threading.

Inbound mail is matched to a conversation by, in order:
1. ``In-Reply-To`` / ``References`` against Message-IDs we stored or sent;
2. a signed reply token in the recipient address: ``reply+<conversation>.<sig>@<inbound domain>``
   (we put it in Reply-To on every outgoing reply, so threads survive clients that drop headers).
"""

import hashlib
import hmac
import re
import uuid
from dataclasses import dataclass
from html.parser import HTMLParser

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.email.types import InboundEmail
from app.models import Conversation, Mailbox, Message, MessageKind, MessageState
from app.services.context import Ctx

MAX_REFERENCES = 20

# ---------------------------------------------------------------- reply tokens


def _sign(conversation_id: uuid.UUID) -> str:
    key = get_settings().secret_key.encode()
    return hmac.new(key, conversation_id.bytes, hashlib.sha256).hexdigest()[:10]


def reply_address(conversation_id: uuid.UUID) -> str:
    domain = get_settings().inbound_domain
    return f"reply+{conversation_id.hex}.{_sign(conversation_id)}@{domain}"


_TOKEN_RE = re.compile(r"^reply\+([0-9a-f]{32})\.([0-9a-f]{10})@(.+)$")


def parse_reply_address(address: str) -> uuid.UUID | None:
    m = _TOKEN_RE.match(address.strip().lower())
    if not m or m.group(3) != get_settings().inbound_domain.lower():
        return None
    conv_id = uuid.UUID(m.group(1))
    return conv_id if hmac.compare_digest(m.group(2), _sign(conv_id)) else None


def _token_conversation_ids(recipients: list[str]) -> list[uuid.UUID]:
    return [cid for r in recipients if (cid := parse_reply_address(r)) is not None]


async def mailbox_from_reply_token(session: AsyncSession, recipients: list[str]) -> Mailbox | None:
    for conv_id in _token_conversation_ids(recipients):
        conv = await session.get(Conversation, conv_id)
        if conv is not None:
            return await session.get(Mailbox, conv.mailbox_id)
    return None


# ---------------------------------------------------------------- matching


async def find_conversation(ctx: Ctx, email: InboundEmail) -> Conversation | None:
    candidates = [m for m in [email.in_reply_to, *reversed(email.references)] if m]
    if candidates:
        conv_id = (
            await ctx.session.execute(
                select(Message.conversation_id)
                .where(
                    Message.workspace_id == ctx.workspace_id,
                    Message.message_id_header.in_(candidates),
                )
                .order_by(Message.created_at.desc(), Message.id.desc())
                .limit(1)
            )
        ).scalar_one_or_none()
        if conv_id is not None:
            return await ctx.session.get(Conversation, conv_id)

    for conv_id in _token_conversation_ids(email.all_recipients):
        conv = await ctx.session.get(Conversation, conv_id)
        if conv is not None and conv.workspace_id == ctx.workspace_id:
            return conv
    return None


# ---------------------------------------------------------------- outbound headers


@dataclass
class OutboundThreading:
    reply_to: str
    in_reply_to: str | None
    references: list[str]


async def outbound_threading(
    session: AsyncSession, conversation: Conversation
) -> OutboundThreading:
    """Headers for a reply: answer the latest message in the thread, carry the chain."""
    last = (
        await session.execute(
            select(Message)
            .where(
                Message.conversation_id == conversation.id,
                Message.message_id_header.is_not(None),
                Message.kind != MessageKind.note,
                Message.state.in_([MessageState.received, MessageState.sent]),
            )
            .order_by(Message.created_at.desc(), Message.id.desc())
            .limit(1)
        )
    ).scalar_one_or_none()
    references: list[str] = []
    if last is not None:
        references = (last.references or "").split()
        references.append(last.message_id_header)
        # Keep the root plus the most recent ids (RFC 5322 recommends trimming long chains).
        if len(references) > MAX_REFERENCES:
            references = [references[0], *references[-(MAX_REFERENCES - 1) :]]
    return OutboundThreading(
        reply_to=reply_address(conversation.id),
        in_reply_to=last.message_id_header if last else None,
        references=references,
    )


# ---------------------------------------------------------------- quote stripping

_QUOTE_HEADERS = [
    # Gmail / Apple Mail: "On Tue, 3 Dec 2026 at 10:00, Name <a@b.c> wrote:" (may wrap)
    re.compile(r"^\s*On\b.{0,300}?\bwrote:\s*$", re.S | re.M),
    # Other languages commonly seen
    re.compile(
        r"^\s*(El|Le|Am|Op|Il)\b.{0,300}?(escribió|a écrit|schrieb|schreef|ha scritto)\s*:\s*$",
        re.S | re.M | re.I,
    ),
    # Outlook
    re.compile(r"^\s*-{2,}\s*Original Message\s*-{2,}\s*$", re.M | re.I),
    re.compile(r"^\s*_{10,}\s*$\n^\s*From:", re.M),
    re.compile(r"^\s*From:\s.+\n\s*(Sent|Date):\s.+\n\s*To:\s", re.M),
    # Forward markers
    re.compile(r"^\s*-{2,}\s*Forwarded message\s*-{2,}\s*$", re.M | re.I),
]
_SIG_DELIM = re.compile(r"^-- ?$", re.M)
_MOBILE_SIGS = re.compile(r"^\s*Sent from my (iPhone|iPad|Android|mobile device).*$", re.M | re.I)


def strip_quoted_text(text: str) -> str:
    """Remove quoted history and signatures from a plain-text email body."""
    if not text:
        return ""
    body = text.replace("\r\n", "\n")
    cut = len(body)
    for pattern in _QUOTE_HEADERS:
        m = pattern.search(body)
        if m and m.start() < cut and body[: m.start()].strip():
            cut = m.start()
    body = body[:cut]

    # Trailing "> quoted" block
    lines = body.rstrip().split("\n")
    while lines and (lines[-1].startswith(">") or not lines[-1].strip()):
        lines.pop()
    body = "\n".join(lines)

    m = _SIG_DELIM.search(body)
    if m and body[: m.start()].strip():
        body = body[: m.start()]
    body = _MOBILE_SIGS.sub("", body)
    return re.sub(r"\n{3,}", "\n\n", body).strip()


class _HTMLToText(HTMLParser):
    """HTML -> text that drops quoted history (blockquotes, Gmail/Outlook reply containers)."""

    SKIP_TAGS = {"style", "script", "head", "title", "blockquote"}
    BLOCK_TAGS = {"p", "div", "br", "li", "tr", "h1", "h2", "h3", "h4", "h5", "h6", "table"}
    QUOTE_MARKERS = ("gmail_quote", "divrplyfwdmsg", "appendonsend", "yahoo_quoted", "moz-cite")

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self.skip_depth = 0
        self.stopped = False

    def handle_starttag(self, tag, attrs):
        if self.stopped:
            return
        marker = " ".join(v or "" for k, v in attrs if k in ("class", "id")).lower()
        if any(q in marker for q in self.QUOTE_MARKERS):
            self.stopped = True  # everything after the reply container is history
            return
        if tag in self.SKIP_TAGS:
            self.skip_depth += 1
        elif tag in self.BLOCK_TAGS and not self.skip_depth:
            self.parts.append("\n")

    def handle_endtag(self, tag):
        if self.stopped:
            return
        if tag in self.SKIP_TAGS and self.skip_depth:
            self.skip_depth -= 1
        elif tag in self.BLOCK_TAGS and not self.skip_depth:
            self.parts.append("\n")

    def handle_data(self, data):
        if not self.stopped and not self.skip_depth:
            self.parts.append(data)

    def text(self) -> str:
        raw = "".join(self.parts)
        lines = [re.sub(r"[ \t\xa0]+", " ", ln).strip() for ln in raw.split("\n")]
        return re.sub(r"\n{3,}", "\n\n", "\n".join(lines)).strip()


def html_to_text(html: str) -> str:
    parser = _HTMLToText()
    parser.feed(html)
    parser.close()
    return parser.text()


def strip_quoted(text: str, html: str) -> str:
    """The new content of a message, without quoted history — what agents and lists show."""
    if text and text.strip():
        return strip_quoted_text(text)
    if html and html.strip():
        return strip_quoted_text(html_to_text(html))
    return ""
