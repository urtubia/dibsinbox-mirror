# Sending and receiving email with Resend

In development, email goes through the **local** provider: replies are caught by Mailpit and
inbound mail is simulated (see the README). In production, set `EMAIL_PROVIDER=resend`.

## 1. Sending

1. In Resend, add and verify each domain your mailboxes send from (for example
   `brightsidebikes.com`), and the domain of `SYSTEM_FROM_EMAIL` (sign-in links, invitations).
2. Create an API key with *sending* access and set `RESEND_API_KEY`.

Replies are sent with DibsInbox's own `Message-ID`, `In-Reply-To` and `References` headers, so
customers' mail apps thread them correctly. The `Message-ID` is also used as Resend's
`Idempotency-Key`, so a retried send is not delivered twice. The Resend email id is stored on the
message (`provider_message_id`) for lookups in the Resend dashboard.

## 2. Receiving

Every mailbox has a forwarding address `<something>@INBOUND_DOMAIN` that customers' mail is
forwarded to. Resend must receive mail for that domain:

1. In Resend, enable **Receiving** on a domain (a subdomain such as `in.yourapp.com` keeps it
   apart from your sending domains) and add the MX record it shows. Set
   `INBOUND_DOMAIN=in.yourapp.com`.
2. Add a webhook for the **`email.received`** event pointing at
   `https://<your API host>/api/inbound/resend`.
3. Copy the webhook's signing secret (`whsec_…`) into `RESEND_WEBHOOK_SECRET`. Requests without a
   valid signature, or older than 5 minutes, are rejected with `403`; with no secret set, every
   webhook is rejected.

What happens to a webhook:

- Other event types (delivered, bounced…) are acknowledged and ignored.
- The event is stored first (deduplicated on Resend's email id, so retries are harmless), then
  processed: DibsInbox fetches the full message from Resend's Receiving API (the original
  message source when available, otherwise the JSON body and attachments) and files it into the
  mailbox whose forwarding address it was sent to.
- If processing fails, the error is recorded on the event and can be retried after a fix with
  `python -m app.cli replay-inbound`.

The API key needs access to the Receiving API (a *full access* key) for this step.

## Settings

| Variable | Purpose |
|---|---|
| `EMAIL_PROVIDER` | `resend` |
| `RESEND_API_KEY` | API key (sending and reading received email) |
| `RESEND_WEBHOOK_SECRET` | Signing secret of the `email.received` webhook |
| `INBOUND_DOMAIN` | Domain of the mailboxes' forwarding addresses, received by Resend |
| `SYSTEM_FROM_EMAIL` / `SYSTEM_FROM_NAME` | Sender of sign-in links and invitations |
