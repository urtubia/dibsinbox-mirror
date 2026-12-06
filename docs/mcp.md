# Connecting Claude (MCP)

The app runs a remote MCP server at **`<PUBLIC_URL>/mcp`** (Streamable HTTP). Claude connects
with OAuth: you sign in to the web app, pick **one workspace**, and approve what the
connection may do. Everything Claude does is recorded in the activity log as
"*you*, via *the connected app*".

## What the connection can do

| Permission (scope) | Tools |
|---|---|
| Read (`inbox:read`) | `list_conversations`, `get_conversation`, `search_conversations`, `list_saved_replies`, `list_mailboxes`, `list_members`, `whoami` |
| Write (`inbox:write`) | `assign_to_me`, `assign`, `set_status` (incl. snooze), `tag_conversation`, `add_note`, `draft_reply` |
| Send (`inbox:send`) | `send_reply` |

**Draft first.** By default Claude can only *draft* replies. Teammates see the draft in the
conversation ("Maya (via connected app)"), edit it if needed, and send it. To let Claude send
directly, a workspace admin turns on **Allow connected apps to send replies** in
**Settings → Claude & connected apps**; then reconnect and approve the *Send* permission. Turning the setting off again
takes effect immediately for existing connections.

Connected apps never get admin rights (settings, mailboxes, members), whatever your role.
You can see and disconnect your connections in **Settings → Claude & connected apps**, which
also shows the connector URL to paste into Claude.

## Claude (claude.ai / desktop / mobile)

The server must be reachable over **public HTTPS** (for local development, use the tunnel:
`docker compose --profile tunnel up` and set `PUBLIC_URL` to the tunnel URL).

1. **Settings → Connectors → Add custom connector**.
2. Name: *DibsInbox*. URL: `https://<your-host>/mcp`. Leave the OAuth client
   fields empty: Claude registers itself.
3. Click **Connect**. You're sent to the app: sign in, choose the workspace, approve.
4. In a chat, enable the connector from the tools menu and ask, for example:
   *"What's unassigned in Support? Take the oldest one and draft a reply."*

**Name and icon.** Claude shows the connector under the name typed when adding it; to rename
it, remove the connector and add it again. The server also advertises its title and icons
(`serverInfo.title`, `serverInfo.icons`) for clients that display them, but claude.ai currently
takes a custom connector's icon from the favicon of the connector's **root domain** (for
`app.example.com`, that's `example.com`), through Google's favicon service. So the icon shows
only if the root domain serves the DibsInbox favicon. Either point the root domain at the same
deployment, or serve `favicon.ico` there yourself (`frontend/public/favicon.ico`). Google's copy
can take a few days to refresh.

## Claude Code

```bash
claude mcp add --transport http dibsinbox https://<your-host>/mcp
```

Then run `/mcp` inside Claude Code, choose **dibsinbox → Authenticate**, and complete sign-in in
the browser. Claude Code uses a loopback redirect, so plain `http://localhost:8000/mcp` works
against a local dev stack too.

## How it works (for developers)

- OAuth 2.1 authorization server built in: metadata at
  `/.well-known/oauth-authorization-server`, PKCE (S256) required, refresh-token rotation.
- Clients register with a **Client ID Metadata Document** (`client_id` is an HTTPS URL) or
  **Dynamic Client Registration** (`POST /oauth/register`).
- `/mcp` answers unauthenticated requests with `401` and
  `WWW-Authenticate: Bearer resource_metadata="<PUBLIC_URL>/.well-known/oauth-protected-resource/mcp"`.
- Each token is bound to one user and one workspace; tools call the same service layer as
  the REST API with an agent actor carrying the granted scopes.
