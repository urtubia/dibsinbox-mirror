# 8. Using Claude

You can connect **Claude** (on the web, desktop or mobile) or **Claude Code** to your workspace.
Claude can then read conversations and help you work through them: summarize a thread, find
everything from one customer, take the oldest unassigned conversation and draft a reply, tag
and close what's done. You ask in plain language; Claude uses the inbox for you.

Each person connects their own Claude account, and Claude acts **as you**: everything it does
is shown in the timeline as “*Your name* via Claude”.

## Connecting Claude

Open **Settings → Claude & connected apps**.

![Claude & connected apps](images/settings-connected-apps.png)

**Claude (web, desktop or mobile)**

1. Copy the **Connector URL**.
2. In Claude, open **Settings → Connectors → Add custom connector**, name it *DibsInbox*
   and paste the URL. (Already added it under another name? Remove it and add it again to
   rename it.)
3. Click **Connect**. You're sent to DibsInbox: sign in if needed, choose the workspace, check
   what Claude will be allowed to do, and click **Allow**.

![Approving the connection](images/consent.png)

4. In a chat, turn the connector on from the tools menu and ask something like:
   *“What's unassigned in Support? Take the oldest one and draft a reply.”*

**Claude Code**

Copy the command shown under **Claude Code** (it looks like
`claude mcp add --transport http dibsinbox https://…/mcp`), run it in your terminal, then type `/mcp`
in Claude Code and choose **dibsinbox → Authenticate**.

## What Claude can do

| Permission | Lets Claude |
|---|---|
| Read conversations, messages, contacts and tags | List, search and read conversations; look up saved replies, mailboxes and teammates. |
| Assign, change status, tag, add notes and write drafts | Assign conversations, change their status, snooze, tag, add internal notes and write **draft** replies. |
| Send email replies on your behalf | Send replies directly. **Off unless an admin allows it** (below). |

Claude can never change settings, mailboxes or members, whatever your role.

## Drafts first

By default Claude **can't send email**. It writes drafts that appear in the conversation for a
person to review, edit and send (see [Drafts written by Claude](04-replying.md#drafts-written-by-claude)).

An admin can turn on **Allow connected apps to send replies** in **Settings → Claude & connected
apps**. People then need to reconnect Claude and approve the *send* permission. Turning the
setting off takes effect immediately, even for existing connections.

## Disconnecting

Under **Your connections** you see the apps you've connected to this workspace, what they may do,
and when they were last used. Click **Disconnect** to cut off access immediately. You can
reconnect at any time.
