import { infiniteQueryOptions, keepPreviousData, queryOptions } from '@tanstack/react-query'

import {
  type ConversationStatus,
  folderCounts,
  listConversations,
  listMailboxes,
  listMembers,
  listTags,
  searchConversations,
} from '@/api/client'

export const FOLDERS = [
  'inbox',
  'mine',
  'unassigned',
  'pending',
  'snoozed',
  'closed',
  'spam',
] as const
export type Folder = (typeof FOLDERS)[number]

export const FOLDER_LABELS: Record<Folder, string> = {
  inbox: 'Inbox',
  mine: 'Mine',
  unassigned: 'Unassigned',
  pending: 'Pending',
  snoozed: 'Snoozed',
  closed: 'Closed',
  spam: 'Spam',
}

/** Search params of the inbox (shared by the list and the open conversation). */
export type InboxSearch = {
  folder?: Folder
  mailbox?: string
  tag?: string
  q?: string
}

export function validateInboxSearch(s: Record<string, unknown>): InboxSearch {
  const str = (v: unknown) => (typeof v === 'string' && v ? v : undefined)
  const folder = FOLDERS.includes(s.folder as Folder) ? (s.folder as Folder) : undefined
  return { folder, mailbox: str(s.mailbox), tag: str(s.tag), q: str(s.q) }
}

type ListQuery = {
  queue?: 'all' | 'mine' | 'unassigned' | 'assigned'
  status?: ConversationStatus[]
  snoozed?: boolean
}

export function folderQuery(folder: Folder = 'inbox'): ListQuery {
  switch (folder) {
    case 'mine':
      return { queue: 'mine', status: ['open'] }
    case 'unassigned':
      return { queue: 'unassigned', status: ['open'] }
    case 'pending':
      return { status: ['pending'] }
    case 'snoozed':
      return { snoozed: true }
    case 'closed':
      return { status: ['closed'] }
    case 'spam':
      return { status: ['spam'] }
    default:
      return { status: ['open'] }
  }
}

export const wsKey = (workspaceId: string) => ['ws', workspaceId] as const

export function conversationsQuery(workspaceId: string, search: InboxSearch) {
  const { folder, mailbox, tag } = search
  return infiniteQueryOptions({
    queryKey: [...wsKey(workspaceId), 'conversations', { folder, mailbox, tag }],
    queryFn: async ({ pageParam }) =>
      (
        await listConversations({
          path: { workspace_id: workspaceId },
          query: {
            ...folderQuery(folder),
            mailbox_id: mailbox,
            tag,
            cursor: pageParam,
            limit: 50,
          },
        })
      ).data,
    initialPageParam: undefined as string | undefined,
    getNextPageParam: (last) => last.next_cursor ?? undefined,
    placeholderData: keepPreviousData,
  })
}

export function searchQuery(workspaceId: string, search: InboxSearch) {
  const { q = '', mailbox, tag } = search
  return queryOptions({
    queryKey: [...wsKey(workspaceId), 'search', { q, mailbox, tag }],
    queryFn: async () =>
      (
        await searchConversations({
          path: { workspace_id: workspaceId },
          query: { q, mailbox_id: mailbox, tag, limit: 50 },
        })
      ).data,
    enabled: q.trim().length > 0,
    placeholderData: keepPreviousData,
  })
}

export const countsQuery = (workspaceId: string) =>
  queryOptions({
    queryKey: [...wsKey(workspaceId), 'counts'],
    queryFn: async () => (await folderCounts({ path: { workspace_id: workspaceId } })).data,
  })

export const mailboxesQuery = (workspaceId: string) =>
  queryOptions({
    queryKey: [...wsKey(workspaceId), 'mailboxes'],
    queryFn: async () => (await listMailboxes({ path: { workspace_id: workspaceId } })).data,
    staleTime: 60_000,
  })

export const tagsQuery = (workspaceId: string) =>
  queryOptions({
    queryKey: [...wsKey(workspaceId), 'tags'],
    queryFn: async () => (await listTags({ path: { workspace_id: workspaceId } })).data,
  })

export const membersQuery = (workspaceId: string) =>
  queryOptions({
    queryKey: [...wsKey(workspaceId), 'members'],
    queryFn: async () => (await listMembers({ path: { workspace_id: workspaceId } })).data,
    staleTime: 60_000,
  })

/** "now", "5m", "3h", "Yesterday", "Mon", "Mar 4", "Mar 4, 2025". */
export function relativeTime(iso: string, now = new Date()): string {
  const t = new Date(iso)
  const s = Math.round((now.getTime() - t.getTime()) / 1000)
  if (s < 60) return 'now'
  if (s < 3600) return `${Math.floor(s / 60)}m`
  const startOfToday = new Date(now.getFullYear(), now.getMonth(), now.getDate()).getTime()
  if (t.getTime() >= startOfToday) return `${Math.floor(s / 3600)}h`
  if (t.getTime() >= startOfToday - 86_400_000) return 'Yesterday'
  if (t.getTime() >= startOfToday - 6 * 86_400_000) {
    return t.toLocaleDateString(undefined, { weekday: 'short' })
  }
  const sameYear = t.getFullYear() === now.getFullYear()
  return t.toLocaleDateString(undefined, {
    month: 'short',
    day: 'numeric',
    ...(sameYear ? {} : { year: 'numeric' }),
  })
}
