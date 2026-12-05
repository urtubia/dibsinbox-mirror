import { queryOptions } from '@tanstack/react-query'

import {
  type ActivityOut,
  type ConversationDetailOut,
  getConversation,
  type MemberOut,
  type MessageOut,
} from '@/api/client'
import { wsKey } from '@/lib/inbox'

export const conversationQuery = (workspaceId: string, number: string) =>
  queryOptions({
    queryKey: [...wsKey(workspaceId), 'conversation', number],
    queryFn: async () =>
      (await getConversation({ path: { workspace_id: workspaceId, ref: number } })).data,
  })

export function attachmentUrl(workspaceId: string, id: string, download = false) {
  return `/api/w/${workspaceId}/attachments/${id}${download ? '?download=true' : ''}`
}

export function formatBytes(n: number) {
  if (n < 1024) return `${n} B`
  if (n < 1024 * 1024) return `${Math.round(n / 1024)} KB`
  return `${(n / 1024 / 1024).toFixed(1)} MB`
}

export function formatDateTime(iso: string) {
  return new Date(iso).toLocaleString(undefined, {
    month: 'short',
    day: 'numeric',
    hour: 'numeric',
    minute: '2-digit',
  })
}

type Names = Map<string, string>

export function memberNames(members: MemberOut[] | undefined): Names {
  return new Map((members ?? []).map((m) => [m.user.id, m.user.name || m.user.email]))
}

/** Who did it: "Maya", "Maya via Claude", "System". */
export function actorLabel(
  names: Names,
  userId: string | null | undefined,
  oauthClientId?: string | null,
  apps: Record<string, string> = {},
) {
  const who = userId ? (names.get(userId) ?? 'A former member') : 'System'
  return oauthClientId ? `${who} via ${apps[oauthClientId] ?? 'a connected app'}` : who
}

const STATUS_WORDS: Record<string, string> = {
  open: 'reopened',
  pending: 'marked as pending',
  closed: 'closed',
  spam: 'marked as spam',
}

/** One-line description of a conversation event, or null to hide it from the timeline. */
export function describeActivity(
  a: ActivityOut,
  names: Names,
  apps: Record<string, string> = {},
): string | null {
  const who = actorLabel(names, a.actor_user_id, a.oauth_client_id, apps)
  const d = a.data as Record<string, unknown>
  const name = (id: unknown) => (typeof id === 'string' ? (names.get(id) ?? 'someone') : 'someone')
  switch (a.action) {
    case 'conversation.assigned':
      return d.self ? `${who} assigned it to themselves` : `${who} assigned it to ${name(d.to)}`
    case 'conversation.unassigned':
      return `${who} unassigned it`
    case 'conversation.status_changed':
      if (a.actor_kind === 'system' && d.to === 'open') return 'Reopened by a new customer message'
      return `${who} ${STATUS_WORDS[String(d.to)] ?? `set status to ${d.to}`}`
    case 'conversation.snoozed':
      return `${who} snoozed it until ${typeof d.until === 'string' ? formatDateTime(d.until) : 'later'}`
    case 'conversation.unsnoozed':
      return d.reason === 'timer'
        ? 'Snooze ended'
        : d.reason === 'reply'
          ? 'Woke up: the customer replied'
          : `${who} unsnoozed it`
    case 'conversation.tagged':
      return `${who} added ${((d.tags as string[]) ?? []).join(', ')}`
    case 'conversation.untagged':
      return `${who} removed ${((d.tags as string[]) ?? []).join(', ')}`
    case 'reply.failed':
      return 'A reply could not be sent'
    default:
      // Messages, notes and drafts are shown as messages themselves.
      return null
  }
}

/** The current user's own (not a connected app's) reply draft. */
export function findMyDraft(c: ConversationDetailOut, userId: string): MessageOut | undefined {
  return c.messages.find(
    (m) =>
      m.kind === 'reply' && m.state === 'draft' && m.author_user_id === userId && !m.oauth_client_id,
  )
}
