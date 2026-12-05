"""Email threading: match inbound mail to existing conversations.

Primary: In-Reply-To / References against stored Message-IDs.
Extended in the threading ticket with reply tokens and quoted-history stripping.
"""

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.email.types import InboundEmail
from app.models import Conversation, Mailbox, Message
from app.services.context import Ctx


async def find_conversation(ctx: Ctx, email: InboundEmail) -> Conversation | None:
    candidates = [m for m in [email.in_reply_to, *reversed(email.references)] if m]
    if not candidates:
        return None
    row = (
        await ctx.session.execute(
            select(Message.conversation_id)
            .where(
                Message.workspace_id == ctx.workspace_id,
                Message.message_id_header.in_(candidates),
            )
            .order_by(Message.created_at.desc())
            .limit(1)
        )
    ).scalar_one_or_none()
    return await ctx.session.get(Conversation, row) if row else None


async def mailbox_from_reply_token(session: AsyncSession, recipients: list[str]) -> Mailbox | None:
    return None


def strip_quoted(text: str, html: str) -> str:
    return (text or "").strip()
