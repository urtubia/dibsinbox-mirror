import { useQuery } from '@tanstack/react-query'
import { getRouteApi } from '@tanstack/react-router'
import { useState } from 'react'

import { createTag, deleteTag, type TagWithCount, updateTag } from '@/api/client'
import { ConfirmButton, NativeSelect, ReadOnlyNote, Section, SettingsPage } from '@/components/settings/kit'
import { TagChip } from '@/components/TagChip'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { tagsQuery } from '@/lib/inbox'
import { useSettingsMutation, useWorkspaceRole } from '@/lib/settings'
import { TAG_COLORS } from '@/lib/tags'

const route = getRouteApi('/_authed/w/$workspaceId/settings/tags')

function ColorSelect(props: { id?: string; label?: string; value: string; onChange: (c: string) => void }) {
  return (
    <NativeSelect
      id={props.id}
      aria-label={props.label}
      value={props.value}
      onChange={(e) => props.onChange(e.target.value)}
      className="capitalize"
    >
      {TAG_COLORS.map((c) => (
        <option key={c} value={c}>
          {c}
        </option>
      ))}
    </NativeSelect>
  )
}

function TagRow({ tag, workspaceId, isAdmin }: { tag: TagWithCount; workspaceId: string; isAdmin: boolean }) {
  const [name, setName] = useState(tag.name)
  const path = { workspace_id: workspaceId, tag_id: tag.id }
  const update = useSettingsMutation(
    workspaceId,
    (body: { name?: string; color?: string }) => updateTag({ path, body }),
    { success: 'Tag updated' },
  )
  const remove = useSettingsMutation(workspaceId, () => deleteTag({ path }), {
    success: `Deleted ${tag.name}`,
  })
  const count = `${tag.conversation_count} conversation${tag.conversation_count === 1 ? '' : 's'}`
  if (!isAdmin) {
    return (
      <li className="flex items-center gap-3 py-2">
        <TagChip name={tag.name} color={tag.color} />
        <span className="ml-auto text-xs text-muted-foreground">{count}</span>
      </li>
    )
  }
  return (
    <li className="flex items-center gap-2 py-2">
      <span className="hidden w-24 shrink-0 truncate sm:block">
        <TagChip name={name || tag.name} color={tag.color} />
      </span>
      <form
        className="flex min-w-0 flex-1 items-center gap-2"
        onSubmit={(e) => {
          e.preventDefault()
          if (name.trim() && name.trim() !== tag.name) update.mutate({ name: name.trim() })
        }}
      >
        <Input
          aria-label={`Name for ${tag.name}`}
          value={name}
          onChange={(e) => setName(e.target.value)}
          onBlur={(e) => e.currentTarget.form?.requestSubmit()}
          className="h-8 min-w-0 flex-1 sm:w-48 sm:flex-none"
        />
        <ColorSelect
          label={`Color for ${tag.name}`}
          value={tag.color}
          onChange={(color) => update.mutate({ color })}
        />
      </form>
      <span className="hidden text-xs whitespace-nowrap text-muted-foreground sm:inline">{count}</span>
      <ConfirmButton
        variant="ghost"
        size="sm"
        title={`Delete the tag “${tag.name}”?`}
        description={`It's removed from ${count}. The conversations themselves stay.`}
        confirmLabel="Delete tag"
        onConfirm={() => remove.mutate()}
      >
        Delete
      </ConfirmButton>
    </li>
  )
}

export function TagsSettings() {
  const { workspaceId } = route.useParams()
  const { isAdmin } = useWorkspaceRole(workspaceId)
  const tags = useQuery(tagsQuery(workspaceId))
  const [name, setName] = useState('')
  const [color, setColor] = useState('gray')
  const create = useSettingsMutation(
    workspaceId,
    () => createTag({ path: { workspace_id: workspaceId }, body: { name: name.trim(), color } }),
    { success: `Created ${name.trim()}`, onSuccess: () => setName('') },
  )
  return (
    <SettingsPage title="Tags" description="Labels for sorting and filtering conversations.">
      <Section title="New tag" description="You can also create tags right from a conversation.">
        <form
          className="flex flex-wrap items-end gap-2"
          onSubmit={(e) => {
            e.preventDefault()
            if (name.trim()) create.mutate()
          }}
        >
          <div className="flex flex-1 flex-col gap-1.5">
            <Label htmlFor="new-tag-name">Name</Label>
            <Input
              id="new-tag-name"
              value={name}
              placeholder="billing"
              onChange={(e) => setName(e.target.value)}
            />
          </div>
          <div className="flex flex-col gap-1.5">
            <Label htmlFor="new-tag-color">Color</Label>
            <ColorSelect id="new-tag-color" value={color} onChange={setColor} />
          </div>
          <Button type="submit" disabled={create.isPending || !name.trim()}>
            Create tag
          </Button>
        </form>
      </Section>
      <Section title={`All tags (${tags.data?.length ?? 0})`}>
        {!isAdmin && (
          <div className="mb-3">
            <ReadOnlyNote>Only admins and owners can rename, recolor or delete tags.</ReadOnlyNote>
          </div>
        )}
        {tags.data?.length === 0 ? (
          <p className="text-sm text-muted-foreground">No tags yet.</p>
        ) : (
          <ul className="-my-2 divide-y">
            {tags.data?.map((t) => (
              <TagRow key={`${t.id}-${t.name}`} tag={t} workspaceId={workspaceId} isAdmin={isAdmin} />
            ))}
          </ul>
        )}
      </Section>
    </SettingsPage>
  )
}
