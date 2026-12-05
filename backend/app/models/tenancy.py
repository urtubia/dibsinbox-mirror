"""Users, workspaces, memberships, mailboxes."""

import uuid
from datetime import datetime

from sqlalchemy import Boolean, DateTime, Enum, ForeignKey, Index, Integer, String, Text, func, text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, CreatedAt, UUIDPk
from app.models.enums import Role


def str_enum(enum_cls):
    """Store enums as plain strings (no native PG enum -> painless migrations)."""
    return Enum(
        enum_cls,
        native_enum=False,
        length=20,
        values_callable=lambda e: [m.value for m in e],
        validate_strings=True,
    )


class User(UUIDPk, CreatedAt, Base):
    __tablename__ = "users"

    email: Mapped[str] = mapped_column(String(320))
    name: Mapped[str] = mapped_column(String(200), default="")
    avatar_url: Mapped[str | None] = mapped_column(String(1000))

    __table_args__ = (Index("uq_users_email_lower", func.lower(email), unique=True),)


class Workspace(UUIDPk, CreatedAt, Base):
    __tablename__ = "workspaces"

    name: Mapped[str] = mapped_column(String(200))
    slug: Mapped[str] = mapped_column(String(100), unique=True)
    # Counter backing the human-friendly per-workspace conversation number (#123).
    conversation_seq: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    # Allow MCP clients to be granted inbox:send (draft-first by default).
    mcp_send_enabled: Mapped[bool] = mapped_column(
        Boolean, default=False, server_default=text("false")
    )


class Membership(CreatedAt, Base):
    __tablename__ = "memberships"

    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    )
    workspace_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("workspaces.id", ondelete="CASCADE"), primary_key=True, index=True
    )
    role: Mapped[Role] = mapped_column(str_enum(Role), default=Role.member)

    user: Mapped[User] = relationship(lazy="joined")


class Invite(UUIDPk, CreatedAt, Base):
    """Pending invitation of an email address to a workspace."""

    __tablename__ = "invites"

    workspace_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("workspaces.id", ondelete="CASCADE"), index=True
    )
    email: Mapped[str] = mapped_column(String(320))
    role: Mapped[Role] = mapped_column(str_enum(Role), default=Role.member)
    invited_by_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL")
    )
    accepted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class Mailbox(UUIDPk, CreatedAt, Base):
    __tablename__ = "mailboxes"

    workspace_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("workspaces.id", ondelete="CASCADE"), index=True
    )
    name: Mapped[str] = mapped_column(String(200))
    inbound_address: Mapped[str] = mapped_column(String(320), unique=True)
    from_name: Mapped[str] = mapped_column(String(200), default="")
    from_address: Mapped[str] = mapped_column(String(320))
    signature: Mapped[str] = mapped_column(Text, default="")
    sending_domain_verified: Mapped[bool] = mapped_column(
        Boolean, default=False, server_default=text("false")
    )
