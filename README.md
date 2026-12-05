# DibsInbox ✋

**DibsInbox** is a modern shared helpdesk inbox — call it, close it. Every email gets claimed.

It starts deliberately small (a solid shared inbox for a support team) and is **AI-first**: nearly all
core functionality is available through a remote **MCP** server, targeting Claude first.

## Vocabulary

| Term | Meaning |
| --- | --- |
| **Call dibs** | Assign a conversation to yourself |
| **Dibsed** | Claimed (has an assignee) |
| **Pass the dibs** | Reassign to someone else |
| **No dibs** | The unassigned queue |
| **Dibs collision** | Two people replying at once |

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
compose.yaml / compose.prod.yml / Caddyfile
```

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

Outgoing mail is caught by Mailpit at http://localhost:8025.

After changing backend dependencies, run `docker compose restart api` (the container runs `uv sync` on start).
