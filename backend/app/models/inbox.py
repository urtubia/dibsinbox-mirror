"""Contacts, conversations, messages, attachments, tags, saved replies."""

import uuid
from datetime import datetime

from sqlalchemy import (
    BigInteger,
    Column,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Table,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB, TSVECTOR
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, CreatedAt, UUIDPk, utcnow
from app.models.enums import ConversationStatus, MessageKind, MessageState, Via
from app.models.tenancy import Mailbox, User, str_enum


class UpdatedAt:
    # App clock (like created_at) so the value is known after flush without a reload.
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow, server_default=func.now()
    )


class Contact(UUIDPk, CreatedAt, Base):
    __tablename__ = "contacts"

    workspace_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("workspaces.id", ondelete="CASCADE"))
    email: Mapped[str] = mapped_column(String(320))
    name: Mapped[str] = mapped_column(String(200), default="")

    __table_args__ = (UniqueConstraint("workspace_id", "email"),)


conversation_tags = Table(
    "conversation_tags",
    Base.metadata,
    Column(
        "conversation_id",
        ForeignKey("conversations.id", ondelete="CASCADE"),
        primary_key=True,
    ),
    Column("tag_id", ForeignKey("tags.id", ondelete="CASCADE"), primary_key=True, index=True),
)


class Tag(UUIDPk, CreatedAt, Base):
    __tablename__ = "tags"

    workspace_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("workspaces.id", ondelete="CASCADE"))
    name: Mapped[str] = mapped_column(String(100))
    color: Mapped[str] = mapped_column(String(20), default="gray")

    __table_args__ = (UniqueConstraint("workspace_id", "name"),)


class Conversation(UUIDPk, CreatedAt, UpdatedAt, Base):
    __tablename__ = "conversations"

    workspace_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("workspaces.id", ondelete="CASCADE"))
    mailbox_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("mailboxes.id", ondelete="CASCADE"))
    number: Mapped[int] = mapped_column(Integer)
    subject: Mapped[str] = mapped_column(String(1000), default="")
    # Snippet of the latest customer/team message, for list views.
    preview: Mapped[str] = mapped_column(String(300), default="", server_default="")
    status: Mapped[ConversationStatus] = mapped_column(
        str_enum(ConversationStatus), default=ConversationStatus.open
    )
    # The dibs: who owns this conversation (null = "No dibs").
    assignee_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL")
    )
    contact_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("contacts.id", ondelete="SET NULL")
    )
    last_message_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    snoozed_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    search_vector: Mapped[str | None] = mapped_column(TSVECTOR, deferred=True)

    mailbox: Mapped[Mailbox] = relationship(lazy="raise")
    assignee: Mapped[User | None] = relationship(lazy="raise")
    contact: Mapped[Contact | None] = relationship(lazy="raise")
    tags: Mapped[list[Tag]] = relationship(secondary=conversation_tags, lazy="raise")

    __table_args__ = (
        UniqueConstraint("workspace_id", "number"),
        Index("ix_conversations_ws_status_last", "workspace_id", "status", "last_message_at"),
        Index("ix_conversations_ws_assignee", "workspace_id", "assignee_id"),
        Index("ix_conversations_snoozed_until", "snoozed_until"),
        Index("ix_conversations_search_vector", "search_vector", postgresql_using="gin"),
    )


class Message(UUIDPk, CreatedAt, UpdatedAt, Base):
    __tablename__ = "messages"

    workspace_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("workspaces.id", ondelete="CASCADE"))
    conversation_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("conversations.id", ondelete="CASCADE")
    )
    kind: Mapped[MessageKind] = mapped_column(str_enum(MessageKind))
    state: Mapped[MessageState] = mapped_column(str_enum(MessageState))
    via: Mapped[Via] = mapped_column(str_enum(Via))
    author_user_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL")
    )
    contact_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("contacts.id", ondelete="SET NULL")
    )
    # Addresses as [{"email": ..., "name": ...}]
    from_: Mapped[dict | None] = mapped_column("from", JSONB)
    to: Mapped[list] = mapped_column(JSONB, default=list)
    cc: Mapped[list] = mapped_column(JSONB, default=list)
    bcc: Mapped[list] = mapped_column(JSONB, default=list)
    subject: Mapped[str] = mapped_column(String(1000), default="")
    body_html: Mapped[str] = mapped_column(Text, default="")
    body_text: Mapped[str] = mapped_column(Text, default="")
    body_stripped: Mapped[str] = mapped_column(Text, default="")  # quoted history removed
    message_id_header: Mapped[str | None] = mapped_column(String(998))
    in_reply_to: Mapped[str | None] = mapped_column(String(998))
    references: Mapped[str | None] = mapped_column(Text)
    provider_message_id: Mapped[str | None] = mapped_column(String(255), index=True)
    oauth_client_id: Mapped[str | None] = mapped_column(String(1000))
    error: Mapped[str | None] = mapped_column(Text)
    sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    __table_args__ = (
        Index("ix_messages_conversation_created", "conversation_id", "created_at"),
        # The same email may legitimately reach two workspaces, so unique per workspace.
        UniqueConstraint("workspace_id", "message_id_header"),
    )


class Attachment(UUIDPk, CreatedAt, Base):
    __tablename__ = "attachments"

    workspace_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("workspaces.id", ondelete="CASCADE"))
    # Nullable: uploads exist before being attached to an outgoing message.
    message_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("messages.id", ondelete="CASCADE"), index=True
    )
    uploaded_by_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL")
    )
    filename: Mapped[str] = mapped_column(String(500))
    content_type: Mapped[str] = mapped_column(String(255))
    size: Mapped[int] = mapped_column(BigInteger)
    content_id: Mapped[str | None] = mapped_column(String(500))  # for inline (cid:) images
    storage_key: Mapped[str] = mapped_column(String(1000), unique=True)


class SavedReply(UUIDPk, CreatedAt, UpdatedAt, Base):
    __tablename__ = "saved_replies"

    workspace_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("workspaces.id", ondelete="CASCADE"), index=True
    )
    mailbox_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("mailboxes.id", ondelete="CASCADE")
    )
    title: Mapped[str] = mapped_column(String(200))
    body: Mapped[str] = mapped_column(Text)
