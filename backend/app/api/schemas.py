"""Shared response schemas."""

import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict

from app.models import ActorKind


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
