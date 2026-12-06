# Deploying DibsInbox

DibsInbox runs as one Docker Compose stack on a single server. Two ways to run it:

- **[Coolify](coolify.md)**: recommended if you already use Coolify. Coolify builds the stack
  from this repository, handles HTTPS and redeploys on push.
- **Plain server (VPS)**: any Linux server with Docker; Caddy handles HTTPS. Steps below.

Either way you also need **Resend** for email: see [Email with Resend](../email-resend.md).

The public landing page (`landing/`) is deployed separately: see [Landing page](landing.md).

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
| `INSTANCE_ADMIN_EMAILS` | yes | Your own address (comma-separated for several). These people can always sign in and create workspaces. See [Who can sign up](#who-can-sign-up). |
| `SIGNUP_MODE` | | `invite_only` (default), `closed` or `open`. |
| `WORKSPACE_CREATION` | | `admins` (default), `allowlisted` or `anyone`. |
| `SIGNUP_ALLOWED_EMAILS`, `SIGNUP_ALLOWED_DOMAINS` | | Addresses or domains that may sign in without an invitation. |
| `SIGNIN_LIMIT_PER_IP` | | Sign-in links per IP address per 15 minutes. Default 10; 0 turns it off. |
| `SIGNIN_DAILY_EMAIL_CAP` | | Sign-in links + invitations sent per day (UTC). Default 50; 0 turns it off. |
| `TURNSTILE_SITE_KEY`, `TURNSTILE_SECRET_KEY` | | Optional [Cloudflare Turnstile](https://developers.cloudflare.com/turnstile/) CAPTCHA on the sign-in form. |

Keep a copy of these values somewhere safe (a password manager): restoring a backup needs the
same `SECRET_KEY` and S3 credentials.

## Who can sign up

A fresh deployment is **invitation-only**: strangers who find the address can't get an account
or create a workspace, and they can't make the server send email.

**Who can sign in**

| Address | `open` | `invite_only` (default) | `closed` |
|---|---|---|---|
| Already has an account | ✅ | ✅ | ✅ |
| In `INSTANCE_ADMIN_EMAILS` | ✅ | ✅ | ✅ |
| Has a pending workspace invitation | ✅ | ✅ | ❌ |
| In `SIGNUP_ALLOWED_EMAILS` / `SIGNUP_ALLOWED_DOMAINS` | ✅ | ✅ | ❌ |
| Anyone else | ✅ | ❌ | ❌ |

Refused addresses see the same "Check your inbox" page, but no email is sent, so the form doesn't
reveal who has an account. Google sign-in follows the same rules.

**Who can create a workspace** (`WORKSPACE_CREATION`)

- `admins` (default): only instance admins.
- `allowlisted`: instance admins and allowlisted addresses.
- `anyone`: anyone who can sign in.

Joining through an invitation always works. People who sign in without a workspace and can't
create one are told to ask their team admin for an invitation.

**Limits**

- At most 5 sign-in links per address and `SIGNIN_LIMIT_PER_IP` (10) per IP address every 15
  minutes.
- At most `SIGNIN_DAILY_EMAIL_CAP` (50) sign-in and invitation emails a day, to protect your
  Resend quota. Past it, the sign-in form says to try again tomorrow, and invitations are still
  created but their email isn't sent (the person can still sign in to join). Customer replies are
  never held back.
- Optionally, a Turnstile CAPTCHA on the sign-in form: create a widget in Cloudflare for your
  domain and set both keys. Leave it off unless you see abuse.

### Bootstrapping a new deployment

1. Before the first deploy, set `INSTANCE_ADMIN_EMAILS=you@yourcompany.com`.
2. Deploy, open the app and sign in with that address. Create the workspace and its first
   mailbox.
3. Invite your team from **Settings → Members**. Each teammate signs in with the invited address.
4. To onboard **another team**, either:
   - create their workspace yourself, invite their lead as **owner**, then leave the workspace
     (recommended: no configuration change), or
   - set `WORKSPACE_CREATION=allowlisted`, add their lead to `SIGNUP_ALLOWED_EMAILS`, and redeploy.
5. To let **a whole company** sign in without invitations, add its domain to
   `SIGNUP_ALLOWED_DOMAINS`. They still need an invitation to join a workspace unless
   `WORKSPACE_CREATION` lets them create one.

Changing these settings takes a restart (Coolify: edit the variable, then *Restart* or
*Redeploy*). Existing accounts keep working in every mode.

## Plain server (VPS)

1. **DNS**: point `inbox.example.com` (an A/AAAA record) at the server. Open ports 80 and 443.
2. **Install Docker** (with the Compose plugin) and clone the repository.
3. **Configure**: create `.env` with the settings above (including `INSTANCE_ADMIN_EMAILS`),
   plus `SITE_ADDRESS=inbox.example.com`.
4. **Start**:

   ```bash
   docker compose -f compose.prod.yml -f compose.vps.yml up -d --build
   ```

   `compose.vps.yml` publishes ports 80/443, and Caddy gets and renews the certificate for
   `SITE_ADDRESS` by itself.
5. **Check**: `https://inbox.example.com/api/health` returns `{"status":"ok","db":"ok"}`.
6. **Email**: set up Resend, with the webhook pointing at
   `https://inbox.example.com/api/inbound/resend` ([guide](../email-resend.md)).
7. **First sign-in**: open the app and sign in with an address from `INSTANCE_ADMIN_EMAILS`.
   Create the workspace and invite the others ([Bootstrapping](#bootstrapping-a-new-deployment)).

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
- **Someone never gets a sign-in email**: on an invitation-only server they need a pending
  invitation, an allowlisted address, or an existing account. Refusals are logged by `api`
  ("sign-in link refused for …"). Also check the daily cap in the `api` logs.
