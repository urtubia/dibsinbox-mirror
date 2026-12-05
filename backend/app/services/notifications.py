"""System emails (invites, sign-in links) sent from DibsInbox itself."""

import html
import logging

from app.config import get_settings
from app.email.provider import get_provider
from app.email.types import Address, OutboundEmail
from app.models import User, Workspace

log = logging.getLogger(__name__)


def _system_from() -> Address:
    s = get_settings()
    return Address(s.system_from_email, s.system_from_name)


async def send_system_email(to: str, subject: str, text: str, html_body: str) -> None:
    try:
        await get_provider().send(
            OutboundEmail(
                from_=_system_from(), to=[Address(to)], subject=subject, text=text, html=html_body
            )
        )
    except Exception:  # noqa: BLE001 - a failed notification must not fail the action
        log.exception("failed to send system email to %s", to)


async def send_invite(*, email: str, workspace: Workspace, inviter: User | None) -> None:
    who = (inviter.name or inviter.email) if inviter else "Someone"
    url = f"{get_settings().web_url}/login?email={email}"
    subject = f"{who} invited you to {workspace.name} on DibsInbox"
    text = (
        f"{who} invited you to join the {workspace.name} shared inbox on DibsInbox.\n\n"
        f"Sign in with this email address to join: {url}\n"
    )
    body = (
        f"<p>{html.escape(who)} invited you to join the <b>{html.escape(workspace.name)}</b> "
        f"shared inbox on DibsInbox.</p>"
        f'<p><a href="{html.escape(url)}">Sign in to join</a></p>'
    )
    await send_system_email(email, subject, text, body)
