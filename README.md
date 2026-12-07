# DibsInbox ✋

**DibsInbox** is a shared helpdesk inbox for support teams: conversations come in by email, get
assigned to a teammate, answered, and closed.

It starts deliberately small (a solid shared inbox for a support team) and is **AI-first**: nearly all
core functionality is available through a remote **MCP** server, targeting Claude first.

The app uses standard helpdesk terms throughout — conversations, assignee, unassigned,
assign to me, open / pending / closed / spam, snooze, notes, drafts, saved replies, tags.

**[User manual](docs/manual/README.md)**: how to use the app, with screenshots. Connecting
Claude: [docs/mcp.md](docs/mcp.md).

## Principles

1. Start small.
2. One service layer, two front doors — REST (for the React app) and MCP both call the same services.
3. Draft first, send second — Claude creates drafts; direct sending is an opt-in workspace setting enforced by OAuth scope.
4. Everything is attributable — "Claude, on behalf of Maya" in one activity log.
5. Runs anywhere — `docker compose up`.
6. No built-in LLM in v1 — Claude via MCP *is* the AI layer.

## Layout

```
backend/    FastAPI app (api, mcp, services, models, email, auth), Alembic
frontend/   Vite + React + TypeScript SPA
landing/    public site (dibsinbox.com), static Astro, deployed separately
compose.yaml (dev) / compose.prod.yml + compose.vps.yml (production; Caddy config in frontend/Caddyfile)
docs/       user manual, deployment, email, MCP
```

Working on the code (people or agents): see [AGENTS.md](AGENTS.md) for conventions and workflow.

## Quick start (dev)

```bash
cp .env.example .env
docker compose up
```

- Web app: http://localhost:5173
- API: http://localhost:8000/api (docs at `/api/docs`)
- Mailpit (outgoing mail): http://localhost:8025
- S3 (SeaweedFS): http://localhost:8333

Ports are overridable via env (`WEB_PORT`, `API_PORT`, `DB_PORT`, `MAILPIT_UI_PORT`, `S3_PORT`).

## Running tests

```bash
# backend — needs a throwaway Postgres (defaults to localhost:5433, override with TEST_DATABASE_URL)
docker run -d --name dibs-test-db -e POSTGRES_USER=dibs -e POSTGRES_PASSWORD=dibs \
  -e POSTGRES_DB=dibsinbox_test -p 5433:5432 postgres:17-alpine
cd backend && uv run pytest

# frontend
cd frontend && npm test
```

CI runs on Forgejo Actions (`.forgejo/workflows/ci.yml`) and needs a runner with the `docker` label.

## Simulating inbound email (dev)

Inbound mail runs through the real pipeline without any provider:

```bash
# HTTP (dev only)
curl -X POST localhost:8000/api/dev/inbound -H 'content-type: application/json' \
  -d '{"to": "acme-support@in.dibsinbox.localhost", "subject": "Where is my order?"}'

# CLI
docker compose exec api python -m app.cli send-sample --to acme-support@in.dibsinbox.localhost

# Re-process failed/unprocessed inbound events (e.g. after fixing a parsing bug)
docker compose exec api python -m app.cli replay-inbound
```

Outgoing mail is caught by Mailpit at http://localhost:8025. In production, email goes through
Resend: see [docs/email-resend.md](docs/email-resend.md).

After changing dependencies, run `docker compose restart api` or `docker compose restart web`
(the containers run `uv sync` / `npm install` on start).

## Deploying

Production runs as one Docker Compose stack (`compose.prod.yml`) behind HTTPS. See
[docs/deploy](docs/deploy/README.md) for a plain server, and [docs/deploy/coolify.md](docs/deploy/coolify.md)
for Coolify.

## Connecting Claude (MCP)

The MCP server lives at `<PUBLIC_URL>/mcp` and uses the app's own OAuth sign-in. Add it to
Claude as a custom connector, or to Claude Code with
`claude mcp add --transport http dibsinbox <PUBLIC_URL>/mcp`. Claude drafts replies by default;
sending directly is an opt-in workspace setting. See [docs/mcp.md](docs/mcp.md).

## API client

The web app uses a typed client generated from the API's OpenAPI schema. After changing
API routes or schemas, regenerate and commit it:

```bash
cd frontend && npm run gen:api
```
