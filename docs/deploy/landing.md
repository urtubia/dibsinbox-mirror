# Deploying the landing page

The public site at **dibsinbox.com** lives in [`landing/`](../../landing). It's a static
[Astro](https://astro.build) site, deployed on its own and separate from the app
(`app.dibsinbox.com`): its own container, its own deploys. In Coolify it's a second resource
on the same server.

The page also gives the Claude connector its icon. claude.ai takes a custom connector's icon
from the favicon of the root domain (see [Name and icon](../mcp.md#claude-claudeai--desktop--mobile)).

## Coolify

1. **New resource.** In the same project, choose **+ New** and add the repository the same way
   you added the app. Branch: `main`.
2. **Build settings:**
   - **Build Pack:** Dockerfile
   - **Base Directory:** `/landing`
   - **Dockerfile Location:** `/Dockerfile`
   - **Ports Exposes:** `80`
3. **Domains:** `dibsinbox.com` and `www.dibsinbox.com`, comma-separated. Use the same scheme as
   the app's domain: `http://…` behind a Cloudflare Tunnel, `https://…` if Coolify handles
   HTTPS itself. The container redirects `www` to the bare domain.
4. **Watch Paths** (under *Advanced*), so each push rebuilds only what changed:
   - landing resource: `landing/**`
   - app resource: `backend/**`, `frontend/**` and `compose.prod.yml`, one per line
5. **Auto-deploy on push.** Look at the push webhook URL Coolify shows for the new resource
   (*Webhooks*). If it's the same URL as the app's, there's nothing to add. Otherwise add it in
   Forgejo the same way as the app's ([Redeploying on push](coolify.md#redeploying-on-push)).
6. **Deploy.** No environment variables are needed. To build for another domain, set
   `SITE_URL` (the landing page's address) and `PUBLIC_APP_URL` (the app's address) as
   **build variables**.

## DNS / Cloudflare Tunnel

- Remove whatever `dibsinbox.com` points at today: a registrar redirect, parking, or an old
  A/CNAME record.
- In the tunnel's **Public Hostnames**, add `dibsinbox.com` and `www.dibsinbox.com` pointing at
  the same service as `app.dibsinbox.com` (Coolify's proxy). The proxy picks the right resource by
  domain.
- Without a tunnel, point A/AAAA records for both names at the server, and Coolify gets the
  certificates.

## Check

- `https://dibsinbox.com` shows the page, and its "Sign in" links go to the app.
- `https://www.dibsinbox.com/anything` redirects to `https://dibsinbox.com/anything`.
- `https://dibsinbox.com/favicon.ico` returns the orange icon. Google's favicon cache, and so the
  icon in Claude's connector list, can take a few days to update.

## Editing the page

```bash
cd landing
npm install
npm run dev        # http://localhost:4321, reloads on save
npm run build      # what the container runs
```

The content is in `src/pages/index.astro` (the feature, step and FAQ lists are at the top of
the file). Icons and the link preview image come from `docs/brand/`: `cd frontend && npm run
icons` regenerates them for both the app and the landing page.

**Search engines and AI assistants.** Keep these in step with the page when the product changes:

- the structured data (schema.org JSON-LD) at the top of `index.astro`: the FAQ part is built
  from the `faqs` list, so it follows automatically;
- `public/llms.txt`, a plain-text summary for AI assistants;
- the title and description, which target the keywords agreed in #102 ("shared inbox for small
  teams", "shared inbox with Claude/AI", "MCP helpdesk"). Don't name or compare against other
  products in public copy (#105).

To check after a deploy: Google's [Rich Results Test](https://search.google.com/test/rich-results),
the [Schema Markup Validator](https://validator.schema.org/) and
[PageSpeed Insights](https://pagespeed.web.dev/).
