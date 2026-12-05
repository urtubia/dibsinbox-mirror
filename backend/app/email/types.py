"""Provider-neutral email data types."""

from dataclasses import dataclass, field
from datetime import datetime


@dataclass(frozen=True)
class Address:
    email: str
    name: str = ""

    def as_dict(self) -> dict:
        return {"email": self.email, "name": self.name}

    @classmethod
    def from_dict(cls, d: dict) -> "Address":
        return cls(email=d["email"], name=d.get("name") or "")


@dataclass
class Attachment:
    filename: str
    content_type: str
    data: bytes
    content_id: str | None = None  # inline images (cid:)


@dataclass
class OutboundEmail:
    from_: Address
    to: list[Address]
    subject: str
    text: str
    html: str | None = None
    cc: list[Address] = field(default_factory=list)
    bcc: list[Address] = field(default_factory=list)
    reply_to: Address | None = None
    message_id: str | None = None  # "<...@...>"; generated if missing
    in_reply_to: str | None = None
    references: list[str] = field(default_factory=list)
    headers: dict[str, str] = field(default_factory=dict)
    attachments: list[Attachment] = field(default_factory=list)


@dataclass
class InboundEmail:
    from_: Address
    to: list[Address]
    subject: str
    text: str
    html: str
    cc: list[Address] = field(default_factory=list)
    # Envelope recipients (who the provider delivered to) — used to route to a mailbox.
    recipients: list[str] = field(default_factory=list)
    message_id: str | None = None
    in_reply_to: str | None = None
    references: list[str] = field(default_factory=list)
    date: datetime | None = None
    attachments: list[Attachment] = field(default_factory=list)
    headers: dict[str, str] = field(default_factory=dict)

    @property
    def all_recipients(self) -> list[str]:
        """Envelope recipients first, then header To/Cc (lower-cased, de-duplicated)."""
        seen: list[str] = []
        for addr in [*self.recipients, *(a.email for a in self.to), *(a.email for a in self.cc)]:
            a = addr.lower()
            if a not in seen:
                seen.append(a)
        return seen
