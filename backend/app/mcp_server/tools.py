"""MCP tools. Agent-oriented (not CRUD mirrors): compact output, conversations by number."""

import uuid
from datetime import datetime
from typing import Annotated, Literal

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.types import ToolAnnotations
from pydantic import Field

from app.mcp_server.server import ctx, current, tool_errors
from app.models import Conversation, ConversationStatus, Mailbox, Message, MessageKind
from app.services import (
    assignment,
    conversations,
    mailboxes,
    messages,
    saved_replies,
    search,
    tags,
    workspaces,
)
from app.services.context import Ctx
from app.services.errors import NotFound

MAX_BODY_CHARS = 8000
READ_ONLY = ToolAnnotations(readOnlyHint=True, openWorldHint=False)
WRITE = ToolAnnotations(readOnlyHint=False, destructiveHint=False, openWorldHint=False)
SEND = ToolAnnotations(readOnlyHint=False, destructiveHint=False, openWorldHint=True)

NO_SEND = (
    "This connection can't send email: replies from connected apps are saved as drafts for a "
    "teammate to review and send. Use draft_reply instead. (A workspace admin can allow "
    "sending in settings; you'd then need to reconnect to grant it.)"
)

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
    register_read_tools(server)
    register_write_tools(server)


def register_read_tools(server: MCPServer) -> None:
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


def _sent_summary(m: Message) -> dict:
    return {
        "message_id": str(m.id),
        "state": m.state.value,
        "to": [_addr(a) for a in m.to],
        "error": m.error,
    }


def register_write_tools(server: MCPServer) -> None:
    @server.tool(
        description=(
            "Assign a conversation to yourself (the person who connected this app). Fails if a "
            "teammate already has it, unless force=true."
        ),
        annotations=WRITE,
    )
    @tool_errors
    async def assign_to_me(number: ConversationNumber, force: bool = False) -> dict:
        c = ctx()
        await assignment.assign_to_me(c, number, force=force)
        await c.commit()
        return conversation_summary(await conversations.resolve(c, number))

    @server.tool(
        description=(
            "Assign a conversation to a teammate (name or email; see list_members), "
            "or pass teammate=null to unassign."
        ),
        annotations=WRITE,
    )
    @tool_errors
    async def assign(number: ConversationNumber, teammate: str | None) -> dict:
        c = ctx()
        user_id = await find_member(c, teammate) if teammate else None
        await assignment.assign(c, number, user_id)
        await c.commit()
        return conversation_summary(await conversations.resolve(c, number))

    @server.tool(
        description=(
            "Set a conversation's status: open, pending (waiting on the customer), closed, or "
            "spam. Optionally snooze it until an ISO 8601 time with timezone; it reopens then."
        ),
        annotations=WRITE,
    )
    @tool_errors
    async def set_status(
        number: ConversationNumber,
        status: Literal["open", "pending", "closed", "spam"],
        snooze_until: Annotated[
            datetime | None, Field(description="e.g. 2026-12-08T09:00:00+00:00")
        ] = None,
    ) -> dict:
        c = ctx()
        await conversations.set_status(c, number, ConversationStatus(status))
        if snooze_until is not None:
            await conversations.snooze(c, number, snooze_until)
        await c.commit()
        return conversation_summary(await conversations.resolve(c, number))

    @server.tool(
        description="Add and/or remove tags on a conversation. New tag names are created.",
        annotations=WRITE,
    )
    @tool_errors
    async def tag_conversation(
        number: ConversationNumber, add: list[str] | None = None, remove: list[str] | None = None
    ) -> dict:
        c = ctx()
        if add:
            await tags.add_tags(c, number, add)
        if remove:
            await tags.remove_tags(c, number, remove)
        await c.commit()
        return conversation_summary(await conversations.resolve(c, number))

    @server.tool(
        description="Add an internal note to a conversation (visible to the team, never emailed).",
        annotations=WRITE,
    )
    @tool_errors
    async def add_note(number: ConversationNumber, text: str) -> dict:
        c = ctx()
        note = await messages.add_note(c, number, body_text=text)
        await c.commit()
        return {"note_id": str(note.id), "conversation": number}

    @server.tool(
        description=(
            "Write (or replace) your draft reply to the customer. It is NOT sent: teammates see "
            "it in the conversation and can edit and send it. Plain text; the mailbox signature "
            "is added when sent. Defaults to replying to the customer."
        ),
        annotations=WRITE,
    )
    @tool_errors
    async def draft_reply(
        number: ConversationNumber,
        text: str,
        cc: Annotated[list[str] | None, Field(description="Extra email addresses")] = None,
    ) -> dict:
        c = ctx()
        draft = await messages.save_draft(
            c, number, body_text=text, cc=[{"email": e} for e in cc] if cc else None
        )
        await c.commit()
        return {
            "draft_id": str(draft.id),
            "conversation": number,
            "to": [_addr(a) for a in draft.to],
            "status": "Saved as a draft for the team to review.",
        }

    @server.tool(
        description=(
            "Send a reply email to the customer now. Only available when the workspace allows "
            "sending from connected apps. With text, sends that; without, sends your current "
            "draft. Optionally set the status afterwards (usually pending or closed)."
        ),
        annotations=SEND,
    )
    @tool_errors
    async def send_reply(
        number: ConversationNumber,
        text: str | None = None,
        status_after: Literal["open", "pending", "closed"] | None = None,
    ) -> dict:
        c = ctx()
        if "inbox:send" not in c.actor.scopes:
            raise ToolError(NO_SEND)
        after = ConversationStatus(status_after) if status_after else None
        if text is not None:
            sent = await messages.reply(c, number, body_text=text, status_after=after)
        else:
            conv = await conversations.resolve(c, number)
            draft = await messages.my_draft(c, conv)
            if draft is None:
                raise ToolError("You have no draft on this conversation; pass text to send.")
            sent = await messages.send(c, draft.id, status_after=after)
        return {"conversation": number, **_sent_summary(sent)}
