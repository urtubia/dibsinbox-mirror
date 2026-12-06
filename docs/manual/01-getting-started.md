# 1. Getting started

## Signing in

DibsInbox doesn't use passwords. Enter your work email and click **Email me a sign-in link**;
open the email and click the link. Links expire after 15 minutes and work once. If your team
has set up Google sign-in you'll also see **Continue with Google**.

![Sign in](images/sign-in.png)

You stay signed in on that browser for 30 days. To sign out, click your name at the bottom of
the sidebar and choose **Sign out**.

> **Invited by a teammate?** Sign in with the address the invitation was sent to; you'll land
> straight in their workspace.

Most DibsInbox servers are **invitation-only**: you can only sign in with an address that was
invited to a workspace (or that the server's administrator has allowed). If you don't receive a
sign-in email, ask your team admin to invite you from **Settings → Members**.

## Light or dark

DibsInbox follows your computer's light or dark setting. To choose yourself, click your name at
the bottom of the sidebar and pick **Light**, **Dark** or **Auto** under *Theme*. The choice is
saved on that browser. In dark mode, ordinary customer emails turn dark too; emails with their
own colours (newsletters, receipts) stay on a white background, the way their senders designed
them.

## Creating a workspace

The first time you sign in without an invitation, you set up your team inbox, if the server
lets you create workspaces. If it doesn't, you'll see *You're not part of a workspace yet*: ask
your team admin to invite you.

- **Company or team name**: the workspace's name. You become its **owner**.
- **First mailbox** and **Address customers write to**: for example *Support* and
  `support@yourcompany.com`. Replies are sent from this address.

![Set up your team inbox](images/welcome.png)

Then:

1. **Forward your email** to the mailbox's forwarding address (below).
2. **Invite your team** from **Settings → Members**.
3. Optionally **add more mailboxes** (for example `billing@`) in
   [Settings → Mailboxes](07-settings.md#mailboxes).

## Connecting your support address

Each mailbox has a unique **forwarding address**, shown in **Settings → Mailboxes**:

![Forwarding address](images/settings-mailboxes.png)

In your email provider, forward mail sent to your support address to this forwarding address:

- **Google Workspace / Gmail:** *Settings → Forwarding and POP/IMAP → Add a forwarding address*,
  or a routing rule in the Admin console for a group address.
- **Microsoft 365 / Outlook:** a mail flow rule or mailbox forwarding in the Exchange admin center.
- **Other providers:** look for “forwarding” or “aliases”.

New emails then appear in the inbox within seconds. Replies you send go out **from your support
address** (for example `support@yourcompany.com`), so customers never see the forwarding address.

> If replies land in customers' spam folders, the email domain needs to be verified with the
> email service (a one-time DNS change). Settings shows a note when this is still to be done;
> ask whoever manages your domain.

## Switching workspaces

If you belong to more than one workspace, click the workspace name at the top of the sidebar to
switch, or choose **New workspace** to create another (shown only if the server lets you create
workspaces).
