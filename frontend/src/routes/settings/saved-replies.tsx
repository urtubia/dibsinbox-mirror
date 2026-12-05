import { useQuery } from '@tanstack/react-query'
import { getRouteApi } from '@tanstack/react-router'
import { Plus } from 'lucide-react'
import { useId, useState } from 'react'

import {
  createSavedReply,
  deleteSavedReply,
  type SavedReplyIn,
  type SavedReplyOut,
  updateSavedReply,
} from '@/api/client'
import { ConfirmButton, NativeSelect, Section, SettingsPage } from '@/components/settings/kit'
import { Button } from '@/components/ui/button'
import { Input, Textarea } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { mailboxesQuery } from '@/lib/inbox'
import { allSavedRepliesQuery, useSettingsMutation } from '@/lib/settings'

const route = getRouteApi('/_authed/w/$workspaceId/settings/saved-replies')

const PLACEHOLDERS = [
  ['{{customer.first_name}}', "Customer's first name"],
  ['{{customer.name}}', "Customer's full name"],
  ['{{customer.email}}', "Customer's email"],
  ['{{user.first_name}}', 'Your first name'],
  ['{{user.name}}', 'Your full name'],
  ['{{mailbox.name}}', 'Mailbox name'],
] as const

function SavedReplyForm({
  workspaceId,
  initial,
  onDone,
}: {
  workspaceId: string
  initial?: SavedReplyOut
  onDone: () => void
}) {
  const mailboxes = useQuery(mailboxesQuery(workspaceId))
  const [f, setF] = useState<SavedReplyIn>({
    title: initial?.title ?? '',
    body: initial?.body ?? '',
    mailbox_id: initial?.mailbox_id ?? null,
  })
  const path = { workspace_id: workspaceId }
  const save = useSettingsMutation(
    workspaceId,
    () =>
      initial
        ? updateSavedReply({ path: { ...path, saved_reply_id: initial.id }, body: f })
        : createSavedReply({ path, body: f }),
    { success: initial ? 'Saved reply updated' : 'Saved reply created', onSuccess: onDone },
  )
  const uid = useId()
  const id = (k: string) => `${uid}-${k}`
  return (
    <form
      className="flex flex-col gap-3"
      onSubmit={(e) => {
        e.preventDefault()
        save.mutate()
      }}
    >
      <div className="grid gap-3 sm:grid-cols-[1fr_14rem]">
        <div className="flex flex-col gap-1.5">
          <Label htmlFor={id('title')}>Title</Label>
          <Input
            id={id('title')}
            required
            value={f.title}
            placeholder="Refund approved"
            onChange={(e) => setF({ ...f, title: e.target.value })}
          />
        </div>
        <div className="flex flex-col gap-1.5">
          <Label htmlFor={id('mailbox')}>Available in</Label>
          <NativeSelect
            id={id('mailbox')}
            value={f.mailbox_id ?? ''}
            onChange={(e) => setF({ ...f, mailbox_id: e.target.value || null })}
          >
            <option value="">All mailboxes</option>
            {mailboxes.data?.map((m) => (
              <option key={m.id} value={m.id}>
                {m.name}
              </option>
            ))}
          </NativeSelect>
        </div>
      </div>
      <div className="flex flex-col gap-1.5">
        <Label htmlFor={id('body')}>Text</Label>
        <Textarea
          id={id('body')}
          required
          rows={6}
          value={f.body}
          placeholder={'Hi {{customer.first_name}},\n\nGood news: your refund has been approved.'}
          onChange={(e) => setF({ ...f, body: e.target.value })}
        />
        <details className="text-xs text-muted-foreground">
          <summary className="cursor-pointer select-none">Fill-in fields you can use</summary>
          <dl className="mt-2 grid grid-cols-[auto_1fr] gap-x-4 gap-y-1">
            {PLACEHOLDERS.map(([code, label]) => (
              <div key={code} className="contents">
                <dt>
                  <code className="rounded bg-muted px-1">{code}</code>
                </dt>
                <dd>{label}</dd>
              </div>
            ))}
          </dl>
        </details>
      </div>
      <div className="flex justify-end gap-2">
        <Button type="button" variant="ghost" onClick={onDone}>
          Cancel
        </Button>
        <Button type="submit" disabled={save.isPending}>
          {initial ? 'Save' : 'Create saved reply'}
        </Button>
      </div>
    </form>
  )
}

export function SavedRepliesSettings() {
  const { workspaceId } = route.useParams()
  const replies = useQuery(allSavedRepliesQuery(workspaceId))
  const mailboxes = useQuery(mailboxesQuery(workspaceId))
  const [editing, setEditing] = useState<string | 'new' | null>(null)
  const mailboxName = (id: string | null) =>
    id ? (mailboxes.data?.find((m) => m.id === id)?.name ?? 'One mailbox') : 'All mailboxes'
  const remove = useSettingsMutation(
    workspaceId,
    (sr: SavedReplyOut) =>
      deleteSavedReply({ path: { workspace_id: workspaceId, saved_reply_id: sr.id } }),
    { success: (_r, sr) => `Deleted “${sr.title}”` },
  )

  return (
    <SettingsPage
      title="Saved replies"
      description="Reusable answers for common questions. Insert them from the composer's Saved replies menu."
    >
      {editing === 'new' ? (
        <Section title="New saved reply">
          <SavedReplyForm workspaceId={workspaceId} onDone={() => setEditing(null)} />
        </Section>
      ) : (
        <div>
          <Button onClick={() => setEditing('new')}>
            <Plus /> New saved reply
          </Button>
        </div>
      )}
      {replies.data?.length === 0 && editing !== 'new' && (
        <p className="text-sm text-muted-foreground">No saved replies yet.</p>
      )}
      {replies.data?.map((sr) =>
        editing === sr.id ? (
          <Section key={sr.id} title={`Edit “${sr.title}”`}>
            <SavedReplyForm workspaceId={workspaceId} initial={sr} onDone={() => setEditing(null)} />
          </Section>
        ) : (
          <Section
            key={sr.id}
            title={sr.title}
            description={mailboxName(sr.mailbox_id)}
            action={
              <div className="flex gap-2">
                <Button variant="outline" size="sm" onClick={() => setEditing(sr.id)}>
                  Edit
                </Button>
                <ConfirmButton
                  variant="ghost"
                  size="sm"
                  title={`Delete “${sr.title}”?`}
                  description="This can't be undone."
                  confirmLabel="Delete"
                  onConfirm={() => remove.mutate(sr)}
                >
                  Delete
                </ConfirmButton>
              </div>
            }
          >
            <p className="line-clamp-4 text-sm whitespace-pre-wrap text-muted-foreground">{sr.body}</p>
          </Section>
        ),
      )}
    </SettingsPage>
  )
}
