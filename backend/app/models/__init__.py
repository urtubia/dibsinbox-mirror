"""SQLAlchemy models. Import every model here so Alembic sees it."""

# Auth tables live in app.auth but must be registered on the same metadata.
from app.auth.models import AuthSession, MagicLinkToken  # noqa: E402
from app.models.base import Base
from app.models.enums import (
    ActorKind,
    ConversationStatus,
    MessageKind,
    MessageState,
    Role,
    Via,
)
from app.models.inbox import (
    Attachment,
    Contact,
    Conversation,
    Message,
    SavedReply,
    Tag,
    conversation_tags,
)
from app.models.ops import Activity, InboundEvent
from app.models.tenancy import Invite, Mailbox, Membership, User, Workspace

__all__ = [
    "AuthSession",
    "MagicLinkToken",
    "Activity",
    "ActorKind",
    "Attachment",
    "Base",
    "Contact",
    "Conversation",
    "ConversationStatus",
    "InboundEvent",
    "Invite",
    "Mailbox",
    "Membership",
    "Message",
    "MessageKind",
    "MessageState",
    "Role",
    "SavedReply",
    "Tag",
    "User",
    "Via",
    "Workspace",
    "conversation_tags",
]

# OAuth tables (app.oauth) — imported last; they reference users/workspaces.
from app.oauth.models import (  # noqa: E402
    OAuthAuthorizationCode,
    OAuthClient,
    OAuthGrant,
    OAuthToken,
)

__all__ += ["OAuthAuthorizationCode", "OAuthClient", "OAuthGrant", "OAuthToken"]
