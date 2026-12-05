"""Inbound event log and activity/audit log."""

import uuid
from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, Index, Integer, String, Text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, CreatedAt, UUIDPk
from app.models.enums import ActorKind
from app.models.tenancy import str_enum


class InboundEvent(UUIDPk, CreatedAt, Base):
    """Raw provider webhook payloads. Store first, process second (idempotent + replayable)."""

    __tablename__ = "inbound_events"

    provider: Mapped[str] = mapped_column(String(50))
    dedupe_key: Mapped[str] = mapped_column(String(500), unique=True)
    payload: Mapped[dict] = mapped_column(JSONB)
    processed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    attempts: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    error: Mapped[str | None] = mapped_column(Text)
    message_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("messages.id", ondelete="SET NULL")
    )

    __table_args__ = (Index("ix_inbound_events_unprocessed", "processed_at", "created_at"),)


class Activity(UUIDPk, CreatedAt, Base):
    """Conversation timeline + audit log: who did what (incl. "Claude, on behalf of Maya")."""

    __tablename__ = "activity"

    workspace_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("workspaces.id", ondelete="CASCADE"))
    conversation_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("conversations.id", ondelete="CASCADE")
    )
    actor_user_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL")
    )
    actor_kind: Mapped[ActorKind] = mapped_column(str_enum(ActorKind))
    oauth_client_id: Mapped[str | None] = mapped_column(String(1000))
    action: Mapped[str] = mapped_column(String(100))
    data: Mapped[dict] = mapped_column(JSONB, default=dict)

    __table_args__ = (
        Index("ix_activity_conversation_created", "conversation_id", "created_at"),
        Index("ix_activity_workspace_created", "workspace_id", "created_at"),
    )
