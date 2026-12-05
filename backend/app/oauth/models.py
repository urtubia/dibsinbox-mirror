"""OAuth 2.1 authorization-server tables. Codes and tokens are stored hashed only.

A *grant* is one user's consent for one client in one workspace. Access and refresh tokens
belong to a grant, so revoking the grant (or detecting refresh-token reuse) kills them all.
"""

import uuid
from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, String, Text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, CreatedAt, UUIDPk


class OAuthClient(UUIDPk, CreatedAt, Base):
    """A registered client: via Dynamic Client Registration or a cached metadata document."""

    __tablename__ = "oauth_clients"

    client_id: Mapped[str] = mapped_column(String(500), unique=True)
    client_name: Mapped[str] = mapped_column(String(200), default="")
    client_uri: Mapped[str] = mapped_column(String(500), default="")
    logo_uri: Mapped[str] = mapped_column(String(500), default="")
    redirect_uris: Mapped[list] = mapped_column(JSONB, default=list)
    # "dcr" (registered here) or "metadata" (client_id is an HTTPS URL to its metadata document)
    source: Mapped[str] = mapped_column(String(20), default="dcr")
    token_endpoint_auth_method: Mapped[str] = mapped_column(String(40), default="none")
    client_secret_hash: Mapped[str | None] = mapped_column(String(64))
    fetched_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class OAuthGrant(UUIDPk, CreatedAt, Base):
    __tablename__ = "oauth_grants"

    client_id: Mapped[str] = mapped_column(String(500), index=True)
    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    workspace_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("workspaces.id", ondelete="CASCADE"), index=True
    )
    scopes: Mapped[str] = mapped_column(Text, default="")
    resource: Mapped[str] = mapped_column(String(500), default="")
    last_used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class OAuthAuthorizationCode(UUIDPk, CreatedAt, Base):
    __tablename__ = "oauth_authorization_codes"

    code_hash: Mapped[str] = mapped_column(String(64), unique=True)
    grant_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("oauth_grants.id", ondelete="CASCADE"))
    redirect_uri: Mapped[str] = mapped_column(String(1000))
    code_challenge: Mapped[str] = mapped_column(String(200))
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class OAuthToken(UUIDPk, CreatedAt, Base):
    """Access or refresh token. Refresh tokens rotate: each use retires it and issues a new one."""

    __tablename__ = "oauth_tokens"

    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    kind: Mapped[str] = mapped_column(String(10))  # "access" | "refresh"
    grant_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("oauth_grants.id", ondelete="CASCADE"), index=True
    )
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
