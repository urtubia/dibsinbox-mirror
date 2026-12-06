"""Who may sign in, who may create workspaces, and limits on sign-in emails.

Configured with SIGNUP_MODE, WORKSPACE_CREATION, INSTANCE_ADMIN_EMAILS, SIGNUP_ALLOWED_* and the
SIGNIN_* limits (see ``app.config``). Development defaults are open; production is invite-only.
"""

import logging
from datetime import UTC, datetime, timedelta

import httpx
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.models import MagicLinkToken
from app.config import get_settings
from app.models import Invite, User

log = logging.getLogger(__name__)

IP_WINDOW = timedelta(minutes=15)
TURNSTILE_VERIFY_URL = "https://challenges.cloudflare.com/turnstile/v0/siteverify"


def _list(value: str) -> set[str]:
    return {v.strip().lower().lstrip("@") for v in value.split(",") if v.strip()}


def is_instance_admin(email: str) -> bool:
    return email.strip().lower() in _list(get_settings().instance_admin_emails)


def is_allowlisted(email: str) -> bool:
    s = get_settings()
    email = email.strip().lower()
    domain = email.rpartition("@")[2]
    return email in _list(s.signup_allowed_emails) or domain in _list(s.signup_allowed_domains)


async def _has_account(session: AsyncSession, email: str) -> bool:
    return (
        await session.scalar(select(User.id).where(func.lower(User.email) == email).limit(1))
    ) is not None


async def _has_pending_invite(session: AsyncSession, email: str) -> bool:
    return (
        await session.scalar(
            select(Invite.id)
            .where(func.lower(Invite.email) == email, Invite.accepted_at.is_(None))
            .limit(1)
        )
    ) is not None


async def may_sign_in(session: AsyncSession, email: str) -> bool:
    """Whether this address may sign in (and get an account on first sign-in)."""
    mode = get_settings().signup_mode
    email = email.strip().lower()
    if mode == "open" or is_instance_admin(email) or await _has_account(session, email):
        return True
    if mode == "invite_only":
        return is_allowlisted(email) or await _has_pending_invite(session, email)
    return False  # closed


def may_create_workspace(user: User) -> bool:
    rule = get_settings().workspace_creation
    if rule == "anyone" or is_instance_admin(user.email):
        return True
    return rule == "allowlisted" and is_allowlisted(user.email)


# ------------------------------------------------------------------ limits


async def ip_over_limit(session: AsyncSession, ip: str) -> bool:
    limit = get_settings().signin_limit_per_ip or 0
    if not ip or limit <= 0:
        return False
    recent = await session.scalar(
        select(func.count()).where(
            MagicLinkToken.ip == ip[:64],
            MagicLinkToken.created_at > datetime.now(UTC) - IP_WINDOW,
        )
    )
    return recent >= limit


async def daily_email_cap_reached(session: AsyncSession) -> bool:
    """Sign-in links + invitations sent since midnight UTC, against SIGNIN_DAILY_EMAIL_CAP."""
    cap = get_settings().signin_daily_email_cap or 0
    if cap <= 0:
        return False
    midnight = datetime.now(UTC).replace(hour=0, minute=0, second=0, microsecond=0)
    links = await session.scalar(select(func.count()).where(MagicLinkToken.created_at >= midnight))
    invites = await session.scalar(select(func.count()).where(Invite.created_at >= midnight))
    if links + invites >= cap:
        log.error("daily sign-in email cap (%s) reached; not sending more today", cap)
        return True
    return False


# ------------------------------------------------------------------ CAPTCHA


def captcha_enabled() -> bool:
    s = get_settings()
    return bool(s.turnstile_site_key and s.turnstile_secret_key)


async def verify_captcha(token: str | None, ip: str = "") -> bool:
    """Check a Cloudflare Turnstile token. Always true when Turnstile isn't configured."""
    if not captcha_enabled():
        return True
    if not token:
        return False
    data = {"secret": get_settings().turnstile_secret_key, "response": token}
    if ip:
        data["remoteip"] = ip
    try:
        async with httpx.AsyncClient(timeout=10) as client:
            r = await client.post(TURNSTILE_VERIFY_URL, data=data)
        return bool(r.json().get("success"))
    except (httpx.HTTPError, ValueError):
        log.exception("Turnstile verification failed")
        return False
