# Deploying with Coolify

Coolify builds `compose.prod.yml` straight from the repository. Its proxy handles the domain and
HTTPS, so DibsInbox's own Caddy only listens on port 80 inside the stack. Read
[Deploying DibsInbox](README.md) first for what the services do and what each setting means.

These steps follow Coolify v4. Labels in its interface move between versions, so look for the
nearest equivalent if one differs.

## 1. Give Coolify access to the repository

For a private Forgejo repository, use a **deploy key**:

1. In Coolify, open **Keys & Tokens → Private Keys** and create (or pick) a key. Copy its public
   key.
2. In Forgejo, open the repository's **Settings → Deploy keys → Add deploy key**, paste it, and
   leave write access off.

## 2. Create the resource

1. In your project, choose **+ New → Private Repository (with Deploy Key)**. Pick the server and
   the key, and enter the repository's **SSH** URL (`git@your-forgejo:owner/dibsinbox.git`).
2. Branch: `main`. **Build Pack: Docker Compose**.
3. **Docker Compose Location**: `/compose.prod.yml`. (Leave `compose.vps.yml` out: Coolify's
   proxy already owns ports 80 and 443.)
4. Load the compose file. Coolify lists the services.

## 3. Set the domain

On the **`web`** service only, set **Domains** to `https://inbox.example.com`. Caddy listens on
port 80, Coolify's default, so no port suffix is needed. Leave the other services without a
domain: they stay on the stack's private network.

Point the domain's DNS (A/AAAA) at the Coolify server. Coolify gets the certificate.

## 4. Environment variables

Coolify shows the variables the compose file uses; the required ones (`PUBLIC_URL`,
`SECRET_KEY`, `POSTGRES_PASSWORD`, `S3_ACCESS_KEY`, `S3_SECRET_KEY`, `INBOUND_DOMAIN`,
`SYSTEM_FROM_EMAIL`, `INSTANCE_ADMIN_EMAILS`) must be filled in before the deploy works. See the
[settings table](README.md#settings) for each one. In short:

```
PUBLIC_URL=https://inbox.example.com      # same as the web domain, no trailing slash
SECRET_KEY=<openssl rand -base64 48>
POSTGRES_PASSWORD=<openssl rand -hex 24>
S3_ACCESS_KEY=<random>
S3_SECRET_KEY=<random>
INBOUND_DOMAIN=in.example.com
SYSTEM_FROM_EMAIL=no-reply@example.com
RESEND_API_KEY=re_...
RESEND_WEBHOOK_SECRET=whsec_...
INSTANCE_ADMIN_EMAILS=you@yourcompany.com   # you can sign in and create workspaces
```

The server starts **invitation-only**: only `INSTANCE_ADMIN_EMAILS`, invited people and
allowlisted addresses can sign in, and only instance admins can create workspaces. See
[Who can sign up](README.md#who-can-sign-up) to change that.

- Don't set `SITE_ADDRESS`: the default `:80` is right behind Coolify.
- Mark the keys and passwords as secret (lock icon) so they're hidden in the interface and logs.
- Leave "build variable" off for all of them: nothing is needed at build time.

## 5. Deploy and check

Click **Deploy**. The first build takes a few minutes. Then:

- `https://inbox.example.com/api/health` returns `{"status":"ok","db":"ok"}`.
- `migrate` shows as **exited**: that's expected, it updates the database and stops. If Coolify
  marks the whole resource as unhealthy because of it, add `exclude_from_hc: true` to the
  `migrate` service in Coolify's compose editor.
- Set up Resend with the webhook URL `https://inbox.example.com/api/inbound/resend`
  ([guide](../email-resend.md)).
- Open the app, sign in with your `INSTANCE_ADMIN_EMAILS` address, create the workspace and
  invite your team ([Bootstrapping](README.md#bootstrapping-a-new-deployment)).

## Redeploying on push

In the resource's **Webhooks** section, Coolify shows a URL and secret for Gitea-style push
webhooks (Forgejo is compatible). In Forgejo, add them under the repository's **Settings →
Webhooks → Add webhook → Forgejo** (or *Gitea*), trigger on push events, branch filter `main`.
Every push to `main` then rebuilds; database migrations run before the new API starts.

Or deploy by hand with **Redeploy**.

## Backups

The `backup` service writes a database dump every night into the `backups` volume (Coolify
prefixes volume names with the resource id; find it under the resource's **Storages**). To make
a dump now or restore one, use the resource's **Terminal**, pick the `backup` container, and run
the commands from [Backups](README.md#backups) without the `docker compose ... exec backup sh -c`
wrapper, for example:

```bash
pg_dump -Fc -f /backups/dibsinbox-manual.dump && ls -lh /backups
```

Stop the resource's `web` and `api` (or the whole resource, then start only `db` and `backup`)
before a restore.

Copy the dumps off the server. Either sync the volume with your own backup tool, or add a
**Scheduled Task** in Coolify (container `backup`) that uploads the newest dump to object storage.
Back up the `s3data` volume too if you use the bundled attachment storage.

## Notes

- **Logs**: each service's logs are under the resource's **Logs**. Start with `api`.
- **WebSockets** (live updates, "who's viewing") work through Coolify's proxy without extra
  settings.
- **Attachments** up to 25 MB pass through both proxies without changes.
- **One-off commands** (for example `python -m app.cli replay-inbound`) run in the `api`
  container from the **Terminal**.
- **Connector icon in Claude**: claude.ai takes it from the favicon of your *root* domain
  (`example.com` for `inbox.example.com`). See [Name and icon](../mcp.md#claude-claudeai--desktop--mobile).
- **Landing page**: deployed as a second resource from the same repository. See
  [Landing page](landing.md), including Watch Paths so each push only rebuilds what changed.
