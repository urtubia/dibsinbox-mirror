# Deploying DibsInbox

DibsInbox runs as one Docker Compose stack on a single server. Two ways to run it:

- **[Coolify](coolify.md)**: recommended if you already use Coolify. Coolify builds the stack
  from this repository, handles HTTPS and redeploys on push.
- **Plain server (VPS)**: any Linux server with Docker; Caddy handles HTTPS. Steps below.

Either way you also need **Resend** for email: see [Email with Resend](../email-resend.md).

## What runs

`compose.prod.yml` defines:

| Service | What it does |
|---|---|
| `web` | Caddy: serves the web app and passes `/api`, `/mcp`, `/oauth` and `/.well-known` to the API (including live updates over WebSocket). |
| `api` | The FastAPI backend and the Claude connector (MCP). |
| `migrate` | Updates the database schema on every deploy, then exits. |
| `db` | PostgreSQL 17. |
| `s3` | SeaweedFS, S3-compatible storage for attachments. Unused if you point `S3_ENDPOINT_URL` at Cloudflare R2 or Amazon S3. |
| `backup` | Dumps the database every night into the `backups` volume. |

The app and its API share **one address** (for example `https://inbox.example.com`). The
Claude connector URL is that address plus `/mcp`.

A server with 1 vCPU and 2 GB of RAM is enough for a small team.

## Settings

Set these in a `.env` file next to `compose.prod.yml`, or in Coolify's *Environment Variables*.
The stack refuses to start without the required ones.

| Variable | Required | Value |
|---|---|---|
| `PUBLIC_URL` | yes | The app's address, `https://inbox.example.com` (no trailing slash). |
| `SECRET_KEY` | yes | At least 32 random characters: `openssl rand -base64 48`. Changing it signs everyone out. |
| `POSTGRES_PASSWORD` | yes | Random: `openssl rand -hex 24`. |
| `S3_ACCESS_KEY`, `S3_SECRET_KEY` | yes | Credentials for attachment storage. For the bundled `s3` service, pick any random values. |
| `INBOUND_DOMAIN` | yes | Domain of the mailboxes' forwarding addresses, received by Resend (for example `in.example.com`). |
| `SYSTEM_FROM_EMAIL` | yes | Sender of sign-in links and invitations, on a domain verified in Resend. |
| `RESEND_API_KEY` | yes* | Resend API key (*required while `EMAIL_PROVIDER=resend`, the default). |
| `RESEND_WEBHOOK_SECRET` | yes | Signing secret of the Resend `email.received` webhook. Without it no inbound email is accepted. |
| `SYSTEM_FROM_NAME` | | Default `DibsInbox`. |
| `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET` | | Enables "Sign in with Google". Redirect URI: `PUBLIC_URL/api/auth/google/callback`. |
| `S3_ENDPOINT_URL`, `S3_BUCKET`, `S3_REGION` | | To use R2/S3 instead of the bundled service, e.g. `https://<account>.r2.cloudflarestorage.com`. The bucket is created on first upload if the key may do so. |
| `BACKUP_KEEP_DAYS` | | Days of database dumps to keep. Default 14. |
| `SITE_ADDRESS` | | How Caddy listens: `:80` (default, behind Coolify) or your domain (plain server). |

Keep a copy of these values somewhere safe (a password manager): restoring a backup needs the
same `SECRET_KEY` and S3 credentials.

## Plain server (VPS)

1. **DNS**: point `inbox.example.com` (an A/AAAA record) at the server. Open ports 80 and 443.
2. **Install Docker** (with the Compose plugin) and clone the repository.
3. **Configure**: create `.env` with the settings above, plus `SITE_ADDRESS=inbox.example.com`.
4. **Start**:

   ```bash
   docker compose -f compose.prod.yml -f compose.vps.yml up -d --build
   ```

   `compose.vps.yml` publishes ports 80/443, and Caddy gets and renews the certificate for
   `SITE_ADDRESS` by itself.
5. **Check**: `https://inbox.example.com/api/health` returns `{"status":"ok","db":"ok"}`.
6. **Email**: set up Resend, with the webhook pointing at
   `https://inbox.example.com/api/inbound/resend` ([guide](../email-resend.md)).
7. **First sign-in**: open the app, enter your email and use the link you receive. The first
   person creates the workspace and invites the others.

**Upgrading**: pull the new code and run the same `up -d --build` command. `migrate` updates the
database before the new API starts.

## Backups

**Database.** The `backup` service writes `dibsinbox-<date>.dump` every 24 hours (and once at
start) into the `backups` volume, and deletes dumps older than `BACKUP_KEEP_DAYS`. Run one now and
list them:

```bash
docker compose -f compose.prod.yml exec backup sh -c 'pg_dump -Fc -f /backups/dibsinbox-manual.dump && ls -lh /backups'
```

These dumps sit on the same server. **Copy them somewhere else** regularly (another machine,
object storage, your backup tool). Find the volume's folder with
`docker volume inspect dibsinbox_backups --format '{{ .Mountpoint }}'`.

**Restoring** a dump (this replaces the current data):

```bash
docker compose -f compose.prod.yml stop web api
docker compose -f compose.prod.yml exec backup sh -c \
  'dropdb --if-exists dibsinbox && createdb dibsinbox && pg_restore --no-owner -d dibsinbox /backups/dibsinbox-<date>.dump'
docker compose -f compose.prod.yml up -d
```

(Use your `POSTGRES_DB` name if you changed it.)

**Attachments.** With the bundled `s3` service, files live in the `s3data` volume: back up that
volume too (stop `s3` for a consistent copy). With R2/S3, use the provider's own durability or
versioning.

## Troubleshooting

- **The stack won't start, "Invalid production settings"**: the API names the setting at fault
  (`docker compose -f compose.prod.yml logs api`).
- **Claude can't connect**: `PUBLIC_URL` must be the exact `https://` address people use, and
  `PUBLIC_URL/.well-known/oauth-authorization-server` must load in a browser.
- **No inbound email**: check the webhook's delivery log in Resend. A `403` means
  `RESEND_WEBHOOK_SECRET` doesn't match; events that failed after being received are kept and can
  be re-run with `docker compose -f compose.prod.yml exec api python -m app.cli replay-inbound`.
- **Sign-in links point at the wrong address**: they use `PUBLIC_URL`.
