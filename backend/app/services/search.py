"""Full-text search over conversations (Postgres tsvector, maintained by triggers)."""

import re
from dataclasses import dataclass

from sqlalchemy import case, func, or_

from app.models import Conversation, ConversationStatus
from app.services.context import Ctx
from app.services.conversations import ConversationFilter, _filtered, _with_relations
from app.services.errors import Invalid

_NUMBER = re.compile(r"^#?(\d{1,9})$")


@dataclass
class SearchResult:
    items: list[Conversation]
    has_more: bool


def default_filter() -> ConversationFilter:
    # Search everything except spam, including snoozed conversations.
    return ConversationFilter(
        statuses=[ConversationStatus.open, ConversationStatus.pending, ConversationStatus.closed],
        snoozed=False,
    )


async def search(
    ctx: Ctx, q: str, f: ConversationFilter | None = None, *, limit: int = 25, offset: int = 0
) -> SearchResult:
    """Ranked search. ``q`` supports web-search syntax: ``"exact phrase"``, ``-exclude``, ``or``.

    A bare number (``42`` or ``#42``) also matches the conversation with that number.
    """
    ctx.require_scope("inbox:read")
    q = (q or "").strip()
    if not q:
        raise Invalid("Search query is empty")
    limit = max(1, min(limit, 100))
    tsq = func.websearch_to_tsquery("english", q)
    match = Conversation.search_vector.op("@@")(tsq)
    rank = func.ts_rank_cd(Conversation.search_vector, tsq)
    if m := _NUMBER.match(q):
        match = or_(match, Conversation.number == int(m.group(1)))
        exact = case((Conversation.number == int(m.group(1)), 10.0), else_=0.0)
        rank = rank + exact

    query = (
        _filtered(ctx, f or default_filter())
        .where(match)
        .order_by(rank.desc(), Conversation.last_message_at.desc(), Conversation.id.desc())
        .offset(max(0, offset))
        .limit(limit + 1)
    )
    rows = list((await ctx.session.execute(_with_relations(query))).scalars())
    return SearchResult(items=rows[:limit], has_more=len(rows) > limit)
