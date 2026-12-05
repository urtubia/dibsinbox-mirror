# Updating the screenshots

The images in [`images/`](images/) are captured from the running dev stack with a fictional demo
workspace (*Brightside Bikes*). No real customer data is involved. Re-capture them whenever the
UI changes:

```bash
docker compose up -d
docker compose exec api uv run python -m app.cli seed-demo --reset   # fresh demo data
cd frontend && npm run manual:screenshots
```

- The script ([`frontend/scripts/capture-manual.mjs`](../../frontend/scripts/capture-manual.mjs))
  drives your installed **Google Chrome** through `playwright-core` (no browser download), at
  1280×800 in the light theme.
- It signs in as the demo users with real sign-in links read from Mailpit, and caches those
  sessions in your temp folder so re-runs don't hit the sign-in rate limit.
- Options (environment variables):
  - `BASE_URL`: the web app (default `http://localhost:5173`; set it if you changed `WEB_PORT`).
  - `MAILPIT_URL`: default `http://localhost:8025`.
  - `ONLY=inbox,presence`: capture only some images (names without `.png`).
  - `HEADED=1`: watch the browser while it works.
- `seed-demo --reset` deletes and recreates the demo workspace; the demo users
  (`maya.chen@example.com`, `sam.rivera@example.com`, `priya.patel@example.com`) stay.

Review the changed images before committing (`git diff --stat docs/manual/images`), and update
the text if the UI changed.
