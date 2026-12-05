import { useQuery } from '@tanstack/react-query'
import { getRouteApi } from '@tanstack/react-router'
import { Plus } from 'lucide-react'
import { useId, useState } from 'react'

import {
  createMailbox,
  deleteMailbox,
  type MailboxCreate,
  type MailboxOut,
  updateMailbox,
} from '@/api/client'
import { ConfirmButton, CopyField, ReadOnlyNote, Section, SettingsPage } from '@/components/settings/kit'
import { Button } from '@/components/ui/button'
import { Input, Textarea } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { mailboxesQuery } from '@/lib/inbox'
import { useSettingsMutation, useWorkspaceRole } from '@/lib/settings'

const route = getRouteApi('/_authed/w/$workspaceId/settings/mailboxes')

type Fields = { name: string; from_name: string; from_address: string; signature: string }

function MailboxForm({
  initial,
  submitLabel,
  pending,
  onSubmit,
  onCancel,
}: {
  initial: Fields
  submitLabel: string
  pending: boolean
  onSubmit: (f: Fields) => void
  onCancel?: () => void
}) {
  const [f, setF] = useState(initial)
  const set = (k: keyof Fields) => (e: { target: { value: string } }) => setF({ ...f, [k]: e.target.value })
  const uid = useId()
  const id = (k: string) => `${uid}-${k}`
  return (
    <form
      className="grid gap-3 sm:grid-cols-2"
      onSubmit={(e) => {
        e.preventDefault()
        onSubmit(f)
      }}
    >
      <div className="flex flex-col gap-1.5">
        <Label htmlFor={id('name')}>Mailbox name</Label>
        <Input id={id('name')} value={f.name} onChange={set('name')} placeholder="Support" required />
      </div>
      <div className="flex flex-col gap-1.5">
        <Label htmlFor={id('from_address')}>Send replies from</Label>
        <Input
          id={id('from_address')}
          type="email"
          value={f.from_address}
          onChange={set('from_address')}
          placeholder="support@yourcompany.com"
          required
        />
      </div>
      <div className="flex flex-col gap-1.5 sm:col-span-2">
        <Label htmlFor={id('from_name')}>Sender name</Label>
        <Input
          id={id('from_name')}
          value={f.from_name}
          onChange={set('from_name')}
          placeholder="Acme Support"
        />
      </div>
      <div className="flex flex-col gap-1.5 sm:col-span-2">
        <Label htmlFor={id('signature')}>Signature</Label>
        <Textarea
          id={id('signature')}
          value={f.signature}
          onChange={set('signature')}
          placeholder={'Best,\nThe Acme team'}
        />
      </div>
      <div className="flex justify-end gap-2 sm:col-span-2">
        {onCancel && (
          <Button type="button" variant="ghost" onClick={onCancel}>
            Cancel
          </Button>
        )}
        <Button type="submit" disabled={pending}>
          {submitLabel}
        </Button>
      </div>
    </form>
  )
}

function MailboxCard({ mb, workspaceId, isAdmin }: { mb: MailboxOut; workspaceId: string; isAdmin: boolean }) {
  const [editing, setEditing] = useState(false)
  const path = { workspace_id: workspaceId, mailbox_id: mb.id }
  const save = useSettingsMutation(workspaceId, (f: Fields) => updateMailbox({ path, body: f }), {
    success: 'Mailbox saved',
    onSuccess: () => setEditing(false),
  })
  const remove = useSettingsMutation(workspaceId, () => deleteMailbox({ path }), {
    success: `Deleted ${mb.name}`,
  })
  return (
    <Section
      title={mb.name}
      description={`Replies are sent as ${mb.from_name ? `${mb.from_name} <${mb.from_address}>` : mb.from_address}`}
      action={
        isAdmin &&
        !editing && (
          <div className="flex gap-2">
            <Button variant="outline" size="sm" onClick={() => setEditing(true)}>
              Edit
            </Button>
            <ConfirmButton
              variant="ghost"
              size="sm"
              title={`Delete ${mb.name}?`}
              description="Its saved replies are deleted too. A mailbox that has conversations can't be deleted."
              confirmLabel="Delete mailbox"
              onConfirm={() => remove.mutate()}
            >
              Delete
            </ConfirmButton>
          </div>
        )
      }
    >
      {editing ? (
        <MailboxForm
          initial={{
            name: mb.name,
            from_name: mb.from_name,
            from_address: mb.from_address,
            signature: mb.signature,
          }}
          submitLabel="Save"
          pending={save.isPending}
          onSubmit={(f) => save.mutate(f)}
          onCancel={() => setEditing(false)}
        />
      ) : (
        <div className="flex flex-col gap-3">
          <div className="flex flex-col gap-1.5">
            <p className="text-sm font-medium">Forwarding address</p>
            <CopyField label="Forwarding address" value={mb.inbound_address} />
            <p className="text-xs text-muted-foreground">
              In your email provider (for example Google Workspace or Microsoft 365), set{' '}
              <span className="font-medium text-foreground">{mb.from_address}</span> to forward
              incoming mail to this address. New emails then show up in this mailbox.
            </p>
          </div>
          {!mb.sending_domain_verified && (
            <ReadOnlyNote>
              The domain of {mb.from_address} isn't verified with the email service yet, so replies
              may land in spam. Your administrator can add the DNS records the email service asks
              for.
            </ReadOnlyNote>
          )}
          {mb.signature && (
            <div>
              <p className="text-sm font-medium">Signature</p>
              <p className="mt-1 text-sm whitespace-pre-wrap text-muted-foreground">{mb.signature}</p>
            </div>
          )}
        </div>
      )}
    </Section>
  )
}

export function MailboxesSettings() {
  const { workspaceId } = route.useParams()
  const { isAdmin } = useWorkspaceRole(workspaceId)
  const mailboxes = useQuery(mailboxesQuery(workspaceId))
  const [adding, setAdding] = useState(false)
  const create = useSettingsMutation(
    workspaceId,
    (body: MailboxCreate) => createMailbox({ path: { workspace_id: workspaceId }, body }),
    { success: (r) => `Created ${r.data.name}`, onSuccess: () => setAdding(false) },
  )

  return (
    <SettingsPage
      title="Mailboxes"
      description="Each mailbox is an address your customers write to, like support@ or billing@."
    >
      {!isAdmin && <ReadOnlyNote>Only admins and owners can add or change mailboxes.</ReadOnlyNote>}
      {isAdmin &&
        (adding ? (
          <Section title="New mailbox">
            <MailboxForm
              initial={{ name: '', from_name: '', from_address: '', signature: '' }}
              submitLabel="Create mailbox"
              pending={create.isPending}
              onSubmit={(f) => create.mutate(f)}
              onCancel={() => setAdding(false)}
            />
          </Section>
        ) : (
          <div>
            <Button onClick={() => setAdding(true)}>
              <Plus /> New mailbox
            </Button>
          </div>
        ))}
      {mailboxes.isPending ? (
        <p className="text-sm text-muted-foreground">Loading…</p>
      ) : mailboxes.data?.length === 0 ? (
        <p className="text-sm text-muted-foreground">No mailboxes yet.</p>
      ) : (
        mailboxes.data?.map((mb) => (
          <MailboxCard key={mb.id} mb={mb} workspaceId={workspaceId} isAdmin={isAdmin} />
        ))
      )}
    </SettingsPage>
  )
}
