"""MCP tools. Agent-oriented (not CRUD mirrors): compact output, conversations by number."""

import uuid
from typing import Annotated, Literal

from mcp.server.mcpserver import MCPServer
from mcp.types import ToolAnnotations
from pydantic import Field

from app.mcp_server.server import ctx, current, tool_errors
from app.models import Conversation, ConversationStatus, Mailbox, Message, MessageKind
from app.services import conversations, mailboxes, saved_replies, search, workspaces
from app.services.context import Ctx
from app.services.errors import NotFound

MAX_BODY_CHARS = 8000
READ_ONLY = ToolAnnotations(readOnlyHint=True, openWorldHint=False)

StatusFilter = Literal["open", "pending", "closed", "spam", "any"]
ConversationNumber = Annotated[int, Field(description="Conversation number, e.g. 42", ge=1)]


# ------------------------------------------------------------------ formatting


def _iso(dt) -> str | None:
    return dt.isoformat(timespec="seconds") if dt else None


def _person(name: str | None, email: str | None) -> str | None:
    if not email:
        return name or None
    return f"{name} <{email}>" if name else email


def _addr(value: dict | None) -> str | None:
    return _person(value.get("name"), value.get("email")) if value else None


def conversation_summary(c: Conversation) -> dict:
    out = {
        "number": c.number,
        "subject": c.subject,
        "status": c.status.value,
        "assignee": c.assignee.name if c.assignee else None,
        "customer": _person(c.contact.name, c.contact.email) if c.contact else None,
        "mailbox": c.mailbox.name,
        "tags": sorted(t.name for t in c.tags),
        "last_activity": _iso(c.last_message_at),
        "preview": c.preview,
    }
    if c.snoozed_until:
        out["snoozed_until"] = _iso(c.snoozed_until)
    return out


def _body(m: Message) -> str:
    text = (m.body_stripped or m.body_text or "").strip()
    if len(text) > MAX_BODY_CHARS:
        text = text[:MAX_BODY_CHARS] + "\n[…truncated]"
    return text


def _statuses(status: StatusFilter) -> list[ConversationStatus]:
    if status == "any":
        return [ConversationStatus.open, ConversationStatus.pending, ConversationStatus.closed]
    return [ConversationStatus(status)]


async def _member_names(c: Ctx) -> dict[uuid.UUID, str]:
    return {m.user_id: m.user.name or m.user.email for m in await workspaces.list_members(c)}


async def find_mailbox(c: Ctx, ref: str) -> Mailbox:
    ref = ref.strip().lower()
    for mb in await mailboxes.list_mailboxes(c):
        if ref in (
            str(mb.id),
            mb.name.lower(),
            mb.inbound_address.lower(),
            mb.from_address.lower(),
        ):
            return mb
    raise NotFound(f"No mailbox named {ref!r}; use list_mailboxes")


async def find_member(c: Ctx, ref: str) -> uuid.UUID:
    """A teammate by id, email or (unambiguous) name."""
    ref = ref.strip().lower()
    members = await workspaces.list_members(c)
    for m in members:
        if ref in (str(m.user_id), m.user.email.lower()):
            return m.user_id
    matches = [m for m in members if (m.user.name or "").lower() == ref]
    if not matches:
        matches = [m for m in members if (m.user.name or "").lower().startswith(ref)]
    if len(matches) == 1:
        return matches[0].user_id
    if matches:
        raise NotFound(f"{ref!r} matches several teammates; use their email")
    raise NotFound(f"No teammate matching {ref!r}; use list_members")


# ------------------------------------------------------------------ tools


def register(server: MCPServer) -> None:
    @server.tool(
        description="Who you're acting as: user, workspace, and what this connection may do.",
        annotations=READ_ONLY,
    )
    @tool_errors
    async def whoami() -> dict:
        info = current().token
        return {
            "user": {"id": str(info.user.id), "name": info.user.name, "email": info.user.email},
            "workspace": {"id": str(info.workspace.id), "name": info.workspace.name},
            "role": info.role.value,
            "scopes": sorted(info.scopes),
            "can_send": "inbox:send" in info.scopes,
        }

    @server.tool(
        description=(
            "List conversations, newest activity first. queue: 'mine' (assigned to you), "
            "'unassigned', 'assigned' or 'all'. Snoozed conversations are hidden unless "
            "snoozed=true. Pass next_cursor back as cursor for more."
        ),
        annotations=READ_ONLY,
    )
    @tool_errors
    async def list_conversations(
        queue: Literal["mine", "unassigned", "assigned", "all"] = "all",
        status: StatusFilter = "open",
        mailbox: Annotated[str | None, Field(description="Mailbox name or address")] = None,
        tag: str | None = None,
        assignee: Annotated[str | None, Field(description="Teammate name or email")] = None,
        snoozed: bool = False,
        limit: Annotated[int, Field(ge=1, le=50)] = 20,
        cursor: str | None = None,
    ) -> dict:
        c = ctx()
        f = conversations.ConversationFilter(
            queue=queue,
            statuses=_statuses(status),
            mailbox_id=(await find_mailbox(c, mailbox)).id if mailbox else None,
            assignee_id=await find_member(c, assignee) if assignee else None,
            tag=tag,
            snoozed=True if snoozed else None,
        )
        page = await conversations.list_conversations(c, f, cursor=cursor, limit=limit)
        return {
            "conversations": [conversation_summary(x) for x in page.items],
            "next_cursor": page.next_cursor,
        }

    @server.tool(
        description=(
            "Read one conversation: customer messages, team replies, internal notes and drafts, "
            "oldest first, with quoted email history stripped."
        ),
        annotations=READ_ONLY,
    )
    @tool_errors
    async def get_conversation(number: ConversationNumber) -> dict:
        c = ctx()
        detail = await conversations.get_detail(c, number)
        names = await _member_names(c)
        messages = []
        for m in detail.messages:
            item = {
                "id": str(m.id),
                "kind": m.kind.value,  # inbound | reply | note
                "at": _iso(m.created_at),
            }
            if m.kind is MessageKind.inbound:
                item["from"] = _addr(m.from_)
            else:
                author = names.get(m.author_user_id, "Someone") if m.author_user_id else "System"
                item["author"] = author + (" (via connected app)" if m.oauth_client_id else "")
                if m.kind is MessageKind.reply:
                    item["state"] = m.state.value
                    item["to"] = [_addr(a) for a in m.to]
                    if m.error:
                        item["error"] = m.error
            item["text"] = _body(m)
            if atts := detail.attachments.get(m.id):
                item["attachments"] = [
                    {"filename": a.filename, "type": a.content_type, "size": a.size} for a in atts
                ]
            messages.append(item)
        return {**conversation_summary(detail.conversation), "messages": messages}

    @server.tool(
        description=(
            "Full-text search across subjects, messages, notes and customer names/emails. "
            'Supports "exact phrase", -exclude and OR. A bare number finds that conversation.'
        ),
        annotations=READ_ONLY,
    )
    @tool_errors
    async def search_conversations(
        query: str,
        status: StatusFilter = "any",
        limit: Annotated[int, Field(ge=1, le=50)] = 10,
    ) -> dict:
        c = ctx()
        f = search.default_filter()
        f.statuses = _statuses(status)
        result = await search.search(c, query, f, limit=limit)
        return {
            "conversations": [conversation_summary(x) for x in result.items],
            "has_more": result.has_more,
        }

    @server.tool(
        description="Saved replies (canned responses) the team uses; optionally for one mailbox.",
        annotations=READ_ONLY,
    )
    @tool_errors
    async def list_saved_replies(mailbox: str | None = None, query: str | None = None) -> dict:
        c = ctx()
        mb = await find_mailbox(c, mailbox) if mailbox else None
        rows = await saved_replies.list_saved_replies(c, mailbox_id=mb.id if mb else None, q=query)
        return {
            "saved_replies": [
                {
                    "id": str(r.id),
                    "title": r.title,
                    "body": r.body,
                    "mailbox_specific": bool(r.mailbox_id),
                }
                for r in rows
            ]
        }

    @server.tool(
        description="The workspace's mailboxes (shared inbox addresses).", annotations=READ_ONLY
    )
    @tool_errors
    async def list_mailboxes() -> dict:
        rows = await mailboxes.list_mailboxes(ctx())
        return {
            "mailboxes": [
                {
                    "name": mb.name,
                    "from": _person(mb.from_name, mb.from_address),
                    "receives_at": mb.inbound_address,
                }
                for mb in rows
            ]
        }

    @server.tool(description="Teammates in this workspace (for assigning).", annotations=READ_ONLY)
    @tool_errors
    async def list_members() -> dict:
        c = ctx()
        c.require_scope("inbox:read")
        return {
            "members": [
                {"name": m.user.name, "email": m.user.email, "role": m.role.value}
                for m in await workspaces.list_members(c)
            ]
        }
