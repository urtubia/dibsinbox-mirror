# 7. Settings

Click **Settings** at the bottom of the sidebar. Everyone can open settings; most changes need
the **admin** or **owner** role. Members see the same pages without the editing controls.

## Roles

| Role | Can |
|---|---|
| **Member** | Work on conversations; create saved replies and tags. |
| **Admin** | Everything a member can, plus manage mailboxes, members, tags and workspace settings. |
| **Owner** | Everything an admin can, plus make others owners. A workspace always has at least one owner. |

## General

![General settings](images/settings-general.png)

- **Workspace name** (admins).
- **Your role** in this workspace.
- **Leave workspace**: removes your access. Conversations assigned to you go back to
  *Unassigned*.

## Mailboxes

![Mailboxes](images/settings-mailboxes.png)

Each mailbox is an address your customers write to.

- **New mailbox**: give it a name (*Support*, *Billing*…) and the address replies are sent from
  (for example `support@yourcompany.com`). Optionally add a **sender name** (“Brightside Bikes”)
  and a **signature** that's added to every reply.
- **Forwarding address**: forward your support address here. See
  [Connecting your support address](01-getting-started.md#connecting-your-support-address).
  Click **Copy** to copy it.
- **Edit** changes the name, sender and signature.
- **Delete** removes a mailbox that has no conversations (its saved replies are deleted too).

## Members

![Members](images/settings-members.png)

- **Invite a teammate**: enter their email, choose a role, and click **Send invitation**. They get an
  email with a link and join when they sign in with that address.
- **Pending invitations** can be revoked until they're accepted.
- Change someone's **role** with the drop-down next to their name. Only owners can make someone an
  owner, or change an owner's role.
- **Remove** takes away their access. Their assigned conversations go back to *Unassigned*.

## Saved replies

![Saved replies](images/settings-saved-replies.png)

Saved replies are reusable answers you insert from the reply box. Anyone can create them.

- **Title**: what you'll pick from the menu.
- **Available in**: all mailboxes, or just one (for example billing answers only in *Billing*).
- **Text**: the answer. These fill-in fields are replaced when you insert it:

| Field | Becomes |
|---|---|
| `{{customer.first_name}}` | The customer's first name |
| `{{customer.name}}` | The customer's full name |
| `{{customer.email}}` | The customer's email address |
| `{{user.first_name}}` | Your first name |
| `{{user.name}}` | Your full name |
| `{{mailbox.name}}` | The mailbox name |

## Tags

![Tags](images/settings-tags.png)

Anyone can create tags here or right from a conversation. Admins can **rename**, **recolor** and
**delete** them. Deleting a tag removes it from its conversations; the conversations stay.

## Claude & connected apps

Where you connect Claude and decide whether it may send email. See [Using Claude](08-claude.md).
