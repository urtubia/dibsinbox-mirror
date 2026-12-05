import { useQuery } from '@tanstack/react-query'
import { Link, useRouterState } from '@tanstack/react-router'
import {
  AlarmClock,
  Ban,
  CheckCircle2,
  Clock,
  Inbox,
  type LucideIcon,
  Mail,
  UserCheck,
  Users,
} from 'lucide-react'

import { TagChip } from '@/components/TagChip'
import {
  countsQuery,
  FOLDER_LABELS,
  type Folder,
  type InboxSearch,
  mailboxesQuery,
  tagsQuery,
} from '@/lib/inbox'
import { cn } from '@/lib/utils'

const FOLDER_ICONS: Record<Folder, LucideIcon> = {
  inbox: Inbox,
  mine: UserCheck,
  unassigned: Users,
  pending: Clock,
  snoozed: AlarmClock,
  closed: CheckCircle2,
  spam: Ban,
}

const itemClass =
  'flex items-center gap-2 rounded-md px-2 py-1.5 text-sm text-sidebar-foreground/80 hover:bg-accent'
const activeClass = 'bg-accent font-medium text-sidebar-foreground'

function Count({ n }: { n?: number }) {
  if (!n) return null
  return <span className="ml-auto text-xs tabular-nums text-muted-foreground">{n}</span>
}

function useInboxSearch(): InboxSearch & { inInbox: boolean } {
  return useRouterState({
    select: (s) => {
      const leaf = s.matches.at(-1)
      const inInbox = s.matches.some((m) => m.routeId.endsWith('/_inbox'))
      return { ...(leaf?.search as InboxSearch), inInbox }
    },
  })
}

export function InboxNav({ workspaceId }: { workspaceId: string }) {
  const counts = useQuery(countsQuery(workspaceId))
  const mailboxes = useQuery(mailboxesQuery(workspaceId))
  const tags = useQuery(tagsQuery(workspaceId))
  const current = useInboxSearch()
  const folder = current.folder ?? 'inbox'
  const c = counts.data
  const folderCount: Partial<Record<Folder, number>> = c
    ? { inbox: c.open, mine: c.mine, unassigned: c.unassigned, pending: c.pending, snoozed: c.snoozed, spam: c.spam }
    : {}

  return (
    <nav aria-label="Inbox" className="flex flex-col gap-4 overflow-y-auto">
      <div className="flex flex-col gap-0.5">
        {(Object.keys(FOLDER_LABELS) as Folder[]).map((f) => {
          const Icon = FOLDER_ICONS[f]
          const active = current.inInbox && folder === f && !current.mailbox && !current.tag && !current.q
          return (
            <Link
              key={f}
              to="/w/$workspaceId"
              params={{ workspaceId }}
              search={f === 'inbox' ? {} : { folder: f }}
              className={cn(itemClass, active && activeClass)}
              aria-current={active ? 'page' : undefined}
            >
              <Icon className="size-4" /> {FOLDER_LABELS[f]}
              <Count n={folderCount[f]} />
            </Link>
          )
        })}
      </div>
      {(mailboxes.data?.length ?? 0) > 1 && (
        <div className="flex flex-col gap-0.5">
          <h2 className="px-2 pb-1 text-xs font-medium text-muted-foreground">Mailboxes</h2>
          {mailboxes.data?.map((m) => {
            const active = current.inInbox && current.mailbox === m.id
            return (
              <Link
                key={m.id}
                to="/w/$workspaceId"
                params={{ workspaceId }}
                search={{ mailbox: m.id }}
                className={cn(itemClass, active && activeClass)}
              >
                <Mail className="size-4" />
                <span className="truncate">{m.name}</span>
                <Count n={c?.mailboxes[m.id]} />
              </Link>
            )
          })}
        </div>
      )}
      {(tags.data?.length ?? 0) > 0 && (
        <div className="flex flex-col gap-0.5">
          <h2 className="px-2 pb-1 text-xs font-medium text-muted-foreground">Tags</h2>
          {tags.data?.map((t) => {
            const active = current.inInbox && current.tag === t.name
            return (
              <Link
                key={t.id}
                to="/w/$workspaceId"
                params={{ workspaceId }}
                search={{ tag: t.name, folder: 'inbox' }}
                className={cn(itemClass, active && activeClass)}
              >
                <TagChip name={t.name} color={t.color} />
              </Link>
            )
          })}
        </div>
      )}
    </nav>
  )
}
