"""Shared response schemas."""

import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field

from app.models import ActorKind, ConversationStatus, MessageKind, MessageState, Via


class ORM(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class ActivityOut(ORM):
    id: uuid.UUID
    conversation_id: uuid.UUID | None
    actor_user_id: uuid.UUID | None
    actor_kind: ActorKind
    oauth_client_id: str | None
    action: str
    data: dict
    created_at: datetime


class UserBrief(ORM):
    id: uuid.UUID
    email: str
    name: str
    avatar_url: str | None = None


class ContactOut(ORM):
    id: uuid.UUID
    email: str
    name: str


class TagOut(ORM):
    id: uuid.UUID
    name: str
    color: str


class MailboxBrief(ORM):
    id: uuid.UUID
    name: str


class ConversationSummary(ORM):
    id: uuid.UUID
    number: int
    subject: str
    preview: str
    status: ConversationStatus
    mailbox: MailboxBrief
    assignee: UserBrief | None
    contact: ContactOut | None
    tags: list[TagOut]
    last_message_at: datetime
    snoozed_until: datetime | None
    closed_at: datetime | None
    created_at: datetime


class ConversationPage(BaseModel):
    items: list[ConversationSummary]
    next_cursor: str | None


class AttachmentBrief(ORM):
    id: uuid.UUID
    filename: str
    content_type: str
    size: int
    content_id: str | None


class EmailAddress(BaseModel):
    email: str
    name: str = ""


class MessageOut(ORM):
    id: uuid.UUID
    kind: MessageKind
    state: MessageState
    via: Via
    author_user_id: uuid.UUID | None
    contact_id: uuid.UUID | None
    oauth_client_id: str | None
    from_: EmailAddress | None = Field(alias="from_", serialization_alias="from")
    to: list[EmailAddress]
    cc: list[EmailAddress]
    subject: str
    body_html: str
    body_text: str
    body_stripped: str
    message_id_header: str | None
    error: str | None
    sent_at: datetime | None
    created_at: datetime
    updated_at: datetime
    attachments: list[AttachmentBrief] = []


class ConversationDetailOut(ConversationSummary):
    messages: list[MessageOut]
    activity: list[ActivityOut]
    app_names: dict[str, str] = {}  # oauth_client_id -> app name, e.g. "Claude"
