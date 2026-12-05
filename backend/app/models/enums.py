from enum import StrEnum


class Role(StrEnum):
    owner = "owner"
    admin = "admin"
    member = "member"


class ConversationStatus(StrEnum):
    open = "open"
    pending = "pending"
    closed = "closed"
    spam = "spam"


class MessageKind(StrEnum):
    inbound = "inbound"  # from the customer
    reply = "reply"  # from the team to the customer
    note = "note"  # internal only


class MessageState(StrEnum):
    draft = "draft"
    queued = "queued"
    sent = "sent"
    failed = "failed"
    received = "received"  # inbound messages


class Via(StrEnum):
    web = "web"
    mcp = "mcp"
    email = "email"
    system = "system"


class ActorKind(StrEnum):
    user = "user"
    agent = "agent"
    system = "system"
