"""Web authentication: magic links and server-side sessions.

Isolated in ``app.auth`` so a hosted provider (e.g. WorkOS) can replace it later.
"""

import hashlib
import html
import logging
import secrets
from datetime import UTC, datetime, timedelta
from urllib.parse import urlencode

from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth import policy
from app.auth.models import AuthSession, MagicLinkToken
from app.config import get_settings
from app.models import User
from app.services.errors import RateLimited, Unauthenticated
from app.services.notifications import send_system_email
from app.services.workspaces import accept_pending_invites

SESSION_COOKIE = "dibs_session"
SESSION_TTL = timedelta(days=30)
SESSION_TOUCH_EVERY = timedelta(hours=1)
MAGIC_LINK_TTL = timedelta(minutes=15)
MAGIC_LINK_LIMIT = 5  # per email per window
MAGIC_LINK_WINDOW = timedelta(minutes=15)

log = logging.getLogger(__name__)


def now() -> datetime:
    return datetime.now(UTC)


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def safe_next(path: str | None) -> str:
    """Only allow local paths as post-login redirects (no open redirects)."""
    if not path or not path.startswith("/") or path.startswith("//") or "\\" in path:
        return "/"
    return path[:500]


# ------------------------------------------------------------------ users


async def find_or_create_user(session: AsyncSession, email: str, name: str = "") -> User:
    email = email.strip().lower()
    user = await session.scalar(select(User).where(func.lower(User.email) == email))
    if user is None:
        user = User(email=email, name=name or email.split("@")[0].replace(".", " ").title())
        session.add(user)
        await session.flush()
    elif name and not user.name:
        user.name = name
    await accept_pending_invites(session, user)
    return user


# ------------------------------------------------------------------ magic links


async def request_magic_link(
    session: AsyncSession, email: str, *, next_path: str | None = None, ip: str = ""
) -> None:
    """Email a single-use sign-in link.

    Silent about whether the account exists or may sign in: refused addresses get the same
    response, and no email is sent.
    """
    email = email.strip().lower()
    if await policy.ip_over_limit(session, ip):
        raise RateLimited("Too many sign-in links requested; try again in a few minutes")
    recent = await session.scalar(
        select(func.count()).where(
            MagicLinkToken.email == email, MagicLinkToken.created_at > now() - MAGIC_LINK_WINDOW
        )
    )
    if recent >= MAGIC_LINK_LIMIT:
        raise RateLimited("Too many sign-in links requested; try again in a few minutes")
    # Checked before the address, so the answer says nothing about who has an account.
    if await policy.daily_email_cap_reached(session):
        raise RateLimited("We can't send more sign-in emails today. Please try again tomorrow.")
    if not await policy.may_sign_in(session, email):
        log.info("sign-in link refused for %s (signup mode %s)", email, _mode())
        return

    token = secrets.token_urlsafe(32)
    session.add(
        MagicLinkToken(
            email=email,
            token_hash=hash_token(token),
            expires_at=now() + MAGIC_LINK_TTL,
            next_path=safe_next(next_path),
            ip=ip[:64],
        )
    )
    await session.commit()

    # The link opens the web app, which POSTs the token: email scanners that prefetch links
    # must not be able to burn the single-use token.
    url = f"{get_settings().web_url}/auth/verify?{urlencode({'token': token})}"
    await send_system_email(
        email,
        "Your DibsInbox sign-in link",
        f"Sign in to DibsInbox:\n\n{url}\n\nThis link expires in 15 minutes and works once. "
        "If you didn't ask for it, ignore this email.",
        f'<p><a href="{html.escape(url)}">Sign in to DibsInbox</a></p>'
        "<p>This link expires in 15 minutes and works once. "
        "If you didn't ask for it, ignore this email.</p>",
    )


async def verify_magic_link(session: AsyncSession, token: str) -> tuple[User, str]:
    """Consume a token. Returns (user, next_path)."""
    row = await session.scalar(
        select(MagicLinkToken)
        .where(MagicLinkToken.token_hash == hash_token(token or ""))
        .with_for_update()
    )
    if row is None or row.used_at is not None or row.expires_at < now():
        raise Unauthenticated("This sign-in link is invalid or has expired")
    row.used_at = now()
    user = await find_or_create_user(session, row.email)
    return user, row.next_path


def _mode() -> str:
    return get_settings().signup_mode or ""


# ------------------------------------------------------------------ sessions


async def create_session(
    session: AsyncSession, user: User, *, user_agent: str = "", ip: str = ""
) -> str:
    token = secrets.token_urlsafe(32)
    t = now()
    session.add(
        AuthSession(
            user_id=user.id,
            token_hash=hash_token(token),
            expires_at=t + SESSION_TTL,
            last_seen_at=t,
            user_agent=user_agent[:500],
            ip=ip[:64],
        )
    )
    await session.flush()
    return token


async def user_for_session(session: AsyncSession, token: str | None) -> User | None:
    if not token:
        return None
    row = await session.scalar(
        select(AuthSession).where(AuthSession.token_hash == hash_token(token))
    )
    t = now()
    if row is None or row.expires_at < t:
        return None
    if t - row.last_seen_at > SESSION_TOUCH_EVERY:  # sliding expiry, without a write per request
        row.last_seen_at = t
        row.expires_at = t + SESSION_TTL
        await session.flush()
    return await session.get(User, row.user_id)


async def delete_session(session: AsyncSession, token: str | None) -> None:
    if token:
        await session.execute(
            delete(AuthSession).where(AuthSession.token_hash == hash_token(token))
        )


def cookie_params() -> dict:
    secure = get_settings().public_url.startswith("https://")
    return {
        "key": SESSION_COOKIE,
        "httponly": True,
        "samesite": "lax",
        "secure": secure,
        "path": "/",
        "max_age": int(SESSION_TTL.total_seconds()),
    }
