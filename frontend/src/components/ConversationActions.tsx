import { useQuery } from '@tanstack/react-query'
import {
  AlarmClock,
  Ban,
  Check,
  CheckCircle2,
  ChevronDown,
  Clock,
  RotateCcw,
  Tag,
  UserCheck,
  UserX,
} from 'lucide-react'
import { useState } from 'react'

import type { ConversationDetailOut } from '@/api/client'
import { UserAvatar } from '@/components/UserAvatar'
import { Button } from '@/components/ui/button'
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuLabel,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from '@/components/ui/dropdown-menu'
import { snoozePresets, useConversationActions } from '@/lib/actions'
import { membersQuery, tagsQuery } from '@/lib/inbox'
import { useMe } from '@/lib/session'

export type Actions = ReturnType<typeof useConversationActions>

function AssigneeMenu({ c, actions, workspaceId }: { c: ConversationDetailOut; actions: Actions; workspaceId: string }) {
  const members = useQuery(membersQuery(workspaceId))
  const label = c.assignee ? c.assignee.name || c.assignee.email : 'Unassigned'
  return (
    <DropdownMenu>
      <DropdownMenuTrigger asChild>
        <Button variant="outline" size="sm" aria-label={`Assignee: ${label}`}>
          {c.assignee ? (
            <UserAvatar name={label} url={c.assignee.avatar_url} className="size-5" />
          ) : (
            <UserX />
          )}
          <span className="max-w-28 truncate">{label}</span>
          <ChevronDown />
        </Button>
      </DropdownMenuTrigger>
      <DropdownMenuContent align="end" className="w-56">
        <DropdownMenuLabel>Assign to</DropdownMenuLabel>
        {members.data?.map((m) => (
          <DropdownMenuItem key={m.user.id} onSelect={() => actions.assignTo.mutate({ user: m.user })}>
            <UserAvatar name={m.user.name || m.user.email} url={m.user.avatar_url} className="size-5" />
            <span className="flex-1 truncate">{m.user.name || m.user.email}</span>
            {c.assignee?.id === m.user.id && <Check />}
          </DropdownMenuItem>
        ))}
        {c.assignee && (
          <>
            <DropdownMenuSeparator />
            <DropdownMenuItem onSelect={() => actions.assignTo.mutate({ user: null })}>
              <UserX /> Unassign
            </DropdownMenuItem>
          </>
        )}
      </DropdownMenuContent>
    </DropdownMenu>
  )
}

function SnoozeMenu({ c, actions }: { c: ConversationDetailOut; actions: Actions }) {
  const [custom, setCustom] = useState('')
  return (
    <DropdownMenu>
      <DropdownMenuTrigger asChild>
        <Button variant="outline" size="sm" aria-label="Snooze">
          <AlarmClock /> {c.snoozed_until ? 'Snoozed' : 'Snooze'}
        </Button>
      </DropdownMenuTrigger>
      <DropdownMenuContent align="end" className="w-60">
        <DropdownMenuLabel>Snooze until</DropdownMenuLabel>
        {snoozePresets().map((p) => (
          <DropdownMenuItem key={p.label} onSelect={() => actions.snoozeUntil.mutate({ until: p.until })}>
            <span className="flex-1">{p.label}</span>
            <span className="text-xs text-muted-foreground">
              {p.until.toLocaleString(undefined, { weekday: 'short', hour: 'numeric', minute: '2-digit' })}
            </span>
          </DropdownMenuItem>
        ))}
        <DropdownMenuSeparator />
        <form
          className="flex gap-1 p-1"
          onSubmit={(e) => {
            e.preventDefault()
            if (custom) actions.snoozeUntil.mutate({ until: new Date(custom) })
          }}
        >
          <input
            type="datetime-local"
            aria-label="Snooze until date and time"
            className="min-w-0 flex-1 rounded border bg-transparent px-1 text-xs"
            value={custom}
            onChange={(e) => setCustom(e.target.value)}
            onKeyDown={(e) => e.stopPropagation()}
          />
          <Button type="submit" size="sm" disabled={!custom}>
            Set
          </Button>
        </form>
        {c.snoozed_until && (
          <>
            <DropdownMenuSeparator />
            <DropdownMenuItem onSelect={() => actions.snoozeUntil.mutate({ until: null })}>
              <RotateCcw /> Unsnooze
            </DropdownMenuItem>
          </>
        )}
      </DropdownMenuContent>
    </DropdownMenu>
  )
}

function StatusControls({ c, actions }: { c: ConversationDetailOut; actions: Actions }) {
  const set = (status: 'open' | 'pending' | 'closed' | 'spam') => actions.changeStatus.mutate({ status })
  const primary =
    c.status === 'closed' || c.status === 'spam' ? (
      <Button size="sm" className="rounded-r-none" onClick={() => set('open')}>
        <RotateCcw /> Reopen
      </Button>
    ) : (
      <Button size="sm" className="rounded-r-none" onClick={() => set('closed')}>
        <CheckCircle2 /> Close
      </Button>
    )
  return (
    <div className="flex">
      {primary}
      <DropdownMenu>
        <DropdownMenuTrigger asChild>
          <Button
            size="sm"
            aria-label="More status options"
            className="rounded-l-none border-l border-primary-foreground/20 px-2"
          >
            <ChevronDown />
          </Button>
        </DropdownMenuTrigger>
        <DropdownMenuContent align="end">
          {c.status !== 'open' && (
            <DropdownMenuItem onSelect={() => set('open')}>
              <RotateCcw /> Reopen
            </DropdownMenuItem>
          )}
          {c.status !== 'pending' && (
            <DropdownMenuItem onSelect={() => set('pending')}>
              <Clock /> Mark as pending
            </DropdownMenuItem>
          )}
          {c.status !== 'spam' && (
            <DropdownMenuItem onSelect={() => set('spam')}>
              <Ban /> Mark as spam
            </DropdownMenuItem>
          )}
        </DropdownMenuContent>
      </DropdownMenu>
    </div>
  )
}

function TagMenu({ c, actions, workspaceId }: { c: ConversationDetailOut; actions: Actions; workspaceId: string }) {
  const tags = useQuery(tagsQuery(workspaceId))
  const [name, setName] = useState('')
  const has = new Set(c.tags.map((t) => t.name))
  const add = (n: string) => {
    const clean = n.trim()
    if (clean && !has.has(clean)) actions.tag.mutate({ name: clean, add: true })
    setName('')
  }
  return (
    <DropdownMenu>
      <DropdownMenuTrigger asChild>
        <Button variant="outline" size="sm" aria-label="Tags">
          <Tag /> Tags
        </Button>
      </DropdownMenuTrigger>
      <DropdownMenuContent align="end" className="w-56">
        <form
          className="p-1"
          onSubmit={(e) => {
            e.preventDefault()
            add(name)
          }}
        >
          <input
            aria-label="New tag"
            placeholder="Add a tag…"
            className="w-full rounded border bg-transparent px-2 py-1 text-sm outline-none"
            value={name}
            onChange={(e) => setName(e.target.value)}
            onKeyDown={(e) => e.stopPropagation()}
          />
        </form>
        {tags.data
          ?.filter((t) => !name || t.name.toLowerCase().includes(name.toLowerCase()))
          .map((t) => (
            <DropdownMenuItem
              key={t.id}
              onSelect={(e) => {
                e.preventDefault()
                actions.tag.mutate({ name: t.name, add: !has.has(t.name) })
              }}
            >
              <span className="flex-1 truncate">{t.name}</span>
              {has.has(t.name) && <Check />}
            </DropdownMenuItem>
          ))}
      </DropdownMenuContent>
    </DropdownMenu>
  )
}

/** Header toolbar: assign, status, snooze, tags. Every change shows instantly. */
export function ConversationActions({
  c,
  actions,
  workspaceId,
}: {
  c: ConversationDetailOut
  actions: Actions
  workspaceId: string
}) {
  const me = useMe()
  const mine = c.assignee?.id === me.user.id
  return (
    <div className="flex flex-wrap items-center gap-2">
      {!mine && (
        <Button variant="outline" size="sm" onClick={() => actions.assignMe.mutate({})}>
          <UserCheck /> Assign to me
        </Button>
      )}
      <AssigneeMenu c={c} actions={actions} workspaceId={workspaceId} />
      <TagMenu c={c} actions={actions} workspaceId={workspaceId} />
      <SnoozeMenu c={c} actions={actions} />
      <StatusControls c={c} actions={actions} />
    </div>
  )
}
