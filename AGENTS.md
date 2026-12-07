# AGENTS.md

Notes for coding agents (and humans) working on DibsInbox. Read [README.md](README.md) for setup;
this file covers how we work and the things that are easy to get wrong.

## What this is

DibsInbox is a shared team inbox (Help Scout–style) that is **AI-first**: almost everything a
person can do in the web app, Claude can do through the MCP connector. Product decisions live in
the Notion page *DibsInbox — Product & Technical Plan*; work is tracked as Forgejo issues.

Principles that shape the code:

- **One service layer, two front doors.** Every action is a function in `backend/app/services/`.
  The REST API (`app/api/`) and the MCP tools (`app/mcp_server/`) are thin wrappers over it. Never
  put business logic in a route or a tool.
- **Draft first.** Claude creates drafts by default; sending needs the `inbox:send` scope, which a
  workspace admin must allow. Keep this enforced at the protocol level, not just in the UI.
- **Everything is attributable.** Every change writes an `activity` row with the actor
  (`user` / `agent` / `system`) and the OAuth client, shown as "Maya via Claude".
- **Standard helpdesk words.** In code, API, UI and docs: *assign to me*, *assigned*,
  *unassigned*, *assignee*. "Dibs" is branding only (#60). Don't bring back "call dibs" wording.
- **Brand:** always written **DibsInbox** (camel case). Orange `#E85E00`, dark orange `#A94400`.

## Layout

```
backend/     FastAPI + SQLAlchemy (async) + Alembic. app/services is the core; api/, mcp_server/,
             auth/, oauth/, email/ (providers), realtime/ (WebSockets + Postgres LISTEN/NOTIFY)
frontend/    Vite + React + TS SPA: TanStack Router/Query, Tailwind v4, shadcn-style components in
             src/components/ui, generated API client in src/api, Caddyfile for production
landing/     Public site at dibsinbox.com (static Astro + Tailwind), deployed separately
docs/        mcp.md, email-resend.md, deploy/, manual/ (end-user manual), brand/ (icon sources)
compose.yaml (dev) · compose.prod.yml (production, standalone) · compose.vps.yml (plain server)
```

## Running things

- Dev stack: `docker compose up` (web :5173, API :8000, Mailpit :8025). Ports are overridable
  (`WEB_PORT`, `API_PORT`, …). **If a port is taken by something else on the machine, change our
  port rather than stopping the other container.** If you move the web port, also set `WEB_URL`
  so sign-in links point at it.
- Demo data: `docker compose exec api python -m app.cli seed-demo` creates the fictional
  "Brightside Bikes" workspace (owner `maya.chen@example.com`, plus Priya Patel and Sam Rivera).
- Signing in locally: request a magic link (`POST /api/auth/magic-link`) and read it from Mailpit
  (`http://localhost:8025/api/v1/...`). There's a per-email limit of 5 links per 15 minutes, so
  scripts should save and reuse the session (Playwright `storageState`).
- Inbound email without a provider: `POST /api/dev/inbound` or
  `python -m app.cli send-sample`; `python -m app.cli replay-inbound` re-processes stored events.
- Browser automation (manual screenshots, icons, demo recordings) uses `playwright-core` with
  the installed Chrome (`channel: 'chrome'`), never a downloaded browser.

## Checks before you open a PR

There's no CI runner yet (#5), so run these yourself and report the results:

```bash
# backend: needs the throwaway test database on :5433 (docker start dibs-test-db)
cd backend && uv run ruff check . && uv run ruff format --check . && uv run pytest

# frontend
cd frontend && npx tsc -b --noEmit && npx vitest run && npm run -s lint && npm run -s build

# landing (only if you touched it)
cd landing && npm run build
```

- `npm run lint` has one known warning in `src/components/ui/button.tsx`; don't add others.
  Files that export React components should export only components (move hooks/helpers out).
- After changing API routes or schemas: `cd frontend && npm run gen:api`, and commit the result.
- For UI changes, **look at them in a browser**: light and dark, and phone width (375px) as
  well as desktop. Tests in jsdom don't apply CSS.

## Backend conventions

- Python 3.13, ruff (line length 100). Async everywhere (`AsyncSession`).
- Service functions take a `Ctx` (session + actor) and raise `DomainError` subclasses
  (`app/services/errors.py`); the API and MCP layers turn those into HTTP errors / tool errors.
- Settings come from env vars via `app/config.py` (pydantic-settings). Production-only
  requirements go in the `_check_production` validator, and new settings go in `.env.example`
  **and** `compose.prod.yml` (use `${VAR:?message}` for required ones) **and** the settings table in
  `docs/deploy/README.md`.
- Schema changes need an Alembic migration.
- MCP tools are written for an agent (task-shaped, readable errors), not as REST mirrors. If you
  change what a tool does, update `docs/mcp.md`.
- Tests: pytest with real Postgres; fixtures that change settings must use `monkeypatch` for
  every attribute they touch, or the change leaks into other tests. Use `.com`/`.net` addresses
  in tests; `.test` fails email validation.

## Frontend conventions

- Code style: 2 spaces, single quotes, **no semicolons**. There is no Prettier config:
  **don't run Prettier over files**, it rewrites the whole file in the wrong style.
- Colours: use the theme tokens (`bg-background`, `text-muted-foreground`, `border`, `bg-primary`,
  …) so dark mode works. If you must use a raw Tailwind colour, add its `dark:` variant.
- Theme: `src/lib/theme.ts` (Light / Dark / Auto, per browser) plus the inline script in
  `index.html`, which applies it before first paint. Keep the two in sync.
- Layout: below `lg` the sidebar is a drawer (`AppShell`); below `md` the inbox shows the list or
  the open conversation, one at a time. Inputs use `text-base md:text-sm` so iOS doesn't zoom.
  Keep tap targets at least ~40px on phones.
- **Customer HTML is only ever rendered by `EmailFrame`** (sandboxed iframe + DOMPurify). Never
  inject email HTML into the app's DOM.
- Tests: Vitest + Testing Library; mock the API with `mockApi` from `src/test/api.ts` and render
  with `renderApp(path)`.
- Icons: edit the SVGs in `docs/brand/`, then `cd frontend && npm run icons`. That regenerates the
  app's PNG/ICO icons and copies them to `landing/public/`.

## Workflow

- **Issues** live on Forgejo: `https://git.littleapp.top/urtubia/dibsinbox`. Labels:
  `type/feature|chore|research`, `area/backend|frontend|mcp|email|auth|infra`,
  `status/todo|in-progress|in-review|done|blocked`. Milestones M0–M5 and Research.
- **Access:** a Forgejo access token lives in `.env` as `FORGEJO_KEY`, with
  `FORGEJO_REPO=https://git.littleapp.top/urtubia/dibsinbox`. If it's missing, ask the user for
  one; don't go looking elsewhere. Never print the token, pass it on a command line, or put it
  in a remote URL. SSH to the server isn't reachable; the remote is HTTPS.
- Use `scripts/forgejo/fj` (run `scripts/forgejo/fj --help`) for issues and PRs (`issues`, `show`,
  `new`, `start`, `comment`, `pr`, `merge`, `close`) and for authenticated git:
  `scripts/forgejo/fj git push -u origin <branch>`, `scripts/forgejo/fj git pull`. It reads `.env`
  and sends the token only in headers.
- When asked to "make a ticket", write it so someone else could pick it up: current state, a
  proposal, and "done when". **Making a ticket is not permission to start it**; wait to be asked.
- One branch per issue: `feat/<n>-slug`, `fix/<n>-slug` or `chore/<slug>`. Set the issue to
  `status/in-progress` when you start.
- Commits: a short imperative summary line, a body that says what changed and why, then
  `Refs #<n>`. PR description: `Closes #<n>`, a "What" section, and a "Checks" section listing what
  you ran and what you looked at in the browser. Squash-merge, then close the issue with a short
  summary comment.
- Keep the docs in the same PR as the change:
  - `docs/manual/` for anything a user would notice (plain language, no code);
  - `docs/deploy/` for settings and infrastructure;
  - `docs/mcp.md` for connector behaviour.
  Manual screenshots are produced by `npm run manual:screenshots` against the demo data.
- When a product or architecture decision changes, update the Notion plan's decisions log and
  status, if you have access.

## Production

- Hosted on **Coolify** (Docker Compose build pack with `/compose.prod.yml`) behind a
  **Cloudflare Tunnel**:
  - the app at `app.dibsinbox.com`;
  - inbound mail via Resend on `in.dibsinbox.com`;
  - attachments on Backblaze B2.
- The landing page is a **separate Coolify resource** with Base Directory `/landing` and
  Dockerfile `/Dockerfile`. The Dockerfile path is relative to the base directory, so don't write
  `/landing/Dockerfile`. Each resource uses Watch Paths so a push only rebuilds what changed.
- `PUBLIC_URL` must be the exact public `https://` address: OAuth/MCP metadata and sign-in links
  depend on it.
- Behind the tunnel, every request appears to come from the tunnel's IP. Until #84 is done,
  production runs with `SIGNIN_LIMIT_PER_IP=0`.
- See `docs/deploy/` for everything else (backups, bootstrapping, who can sign up).

## Safety

- Never commit or print secrets: `.env`, `.env.*`, `,envprod`, editor swap files, tokens. Use
  `git add <paths>`, never `git add -A`.
- Don't stop, remove or reuse containers and ports that belong to other projects on the machine.
- `demo-video/` is local-only (excluded from git); keep it that way.
- Don't send customer or user data to outside services from scripts or tests.
