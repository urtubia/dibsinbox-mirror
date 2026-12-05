import { type InfiniteData, useMutation, useQueryClient } from '@tanstack/react-query'
import { toast } from 'sonner'

import {
  addTags,
  assign,
  assignToMe,
  type ConversationDetailOut,
  type ConversationPage,
  type ConversationStatus,
  type ConversationSummary,
  isApiError,
  removeTags,
  setStatus,
  snooze,
  unsnooze,
  type UserBrief,
} from '@/api/client'
import { conversationQuery, formatDateTime } from '@/lib/conversation'
import { wsKey } from '@/lib/inbox'

type Patch = Partial<ConversationSummary>

/**
 * A conversation action that updates the screen immediately (detail + any list containing
 * it), rolls back if the server refuses, and reconciles with the server afterwards.
 */
function useConversationMutation<V>(
  workspaceId: string,
  number: number,
  {
    patch,
    run,
    success,
    onError,
  }: {
    patch: (vars: V, current: ConversationDetailOut | undefined) => Patch
    run: (vars: V) => Promise<ConversationSummary>
    success?: (vars: V) => string | undefined
    onError?: (error: Error, vars: V) => boolean // return true if handled
  },
) {
  const queryClient = useQueryClient()
  const detailKey = conversationQuery(workspaceId, String(number)).queryKey
  const listKey = [...wsKey(workspaceId), 'conversations']

  return useMutation({
    mutationFn: run,
    onMutate: async (vars: V) => {
      await queryClient.cancelQueries({ queryKey: detailKey })
      const detail = queryClient.getQueryData<ConversationDetailOut>(detailKey)
      const lists = queryClient.getQueriesData<InfiniteData<ConversationPage>>({ queryKey: listKey })
      const changes = patch(vars, detail)
      if (detail) queryClient.setQueryData(detailKey, { ...detail, ...changes })
      queryClient.setQueriesData<InfiniteData<ConversationPage>>({ queryKey: listKey }, (data) =>
        data && {
          ...data,
          pages: data.pages.map((p) => ({
            ...p,
            items: p.items.map((c) => (c.number === number ? { ...c, ...changes } : c)),
          })),
        },
      )
      return { detail, lists }
    },
    onError: (error, vars, context) => {
      if (context?.detail) queryClient.setQueryData(detailKey, context.detail)
      for (const [key, data] of context?.lists ?? []) queryClient.setQueryData(key, data)
      if (!onError?.(error, vars)) toast.error(error.message)
    },
    onSuccess: (summary, vars) => {
      const detail = queryClient.getQueryData<ConversationDetailOut>(detailKey)
      if (detail) queryClient.setQueryData(detailKey, { ...detail, ...summary })
      const msg = success?.(vars)
      if (msg) toast.success(msg)
    },
    onSettled: () => queryClient.invalidateQueries({ queryKey: wsKey(workspaceId) }),
  })
}

export function useConversationActions(
  workspaceId: string,
  number: number,
  me: UserBrief,
) {
  const path = { workspace_id: workspaceId, ref: String(number) }

  const assignMe = useConversationMutation<{ force?: boolean }>(workspaceId, number, {
    patch: () => ({ assignee: me }),
    run: async ({ force }) => (await assignToMe({ path, body: { force: force ?? false } })).data,
    onError: (error) => {
      if (isApiError(error, 409) && error.details.reason === 'already_assigned') {
        toast.warning(error.message, {
          action: { label: 'Take it', onClick: () => assignMe.mutate({ force: true }) },
        })
        return true
      }
      return false
    },
  })

  const assignTo = useConversationMutation<{ user: UserBrief | null }>(workspaceId, number, {
    patch: ({ user }) => ({ assignee: user }),
    run: async ({ user }) => (await assign({ path, body: { user_id: user?.id ?? null } })).data,
  })

  const changeStatus = useConversationMutation<{ status: ConversationStatus }>(
    workspaceId,
    number,
    {
      patch: ({ status }) => ({
        status,
        ...(status === 'closed' || status === 'spam' ? { snoozed_until: null } : {}),
      }),
      run: async ({ status }) => (await setStatus({ path, body: { status } })).data,
      success: ({ status }) =>
        ({ closed: 'Closed', pending: 'Marked as pending', spam: 'Marked as spam', open: 'Reopened' })[
          status
        ],
    },
  )

  const snoozeUntil = useConversationMutation<{ until: Date | null }>(workspaceId, number, {
    patch: ({ until }) => ({ snoozed_until: until?.toISOString() ?? null }),
    run: async ({ until }) =>
      until
        ? (await snooze({ path, body: { until: until.toISOString() } })).data
        : (await unsnooze({ path })).data,
    success: ({ until }) => (until ? `Snoozed until ${formatDateTime(until.toISOString())}` : 'Unsnoozed'),
  })

  const tag = useConversationMutation<{ name: string; add: boolean }>(workspaceId, number, {
    patch: ({ name, add }, current) => {
      const tags = current?.tags ?? []
      return {
        tags: add
          ? [...tags.filter((t) => t.name !== name), { id: `new-${name}`, name, color: 'gray' }]
          : tags.filter((t) => t.name !== name),
      }
    },
    run: async ({ name, add }) =>
      (add
        ? await addTags({ path, body: { names: [name] } })
        : await removeTags({ path, body: { names: [name] } })
      ).data,
  })

  return { assignMe, assignTo, changeStatus, snoozeUntil, tag }
}

/** Snooze presets: later today (+3h), tomorrow 9:00, next Monday 9:00. */
export function snoozePresets(now = new Date()): { label: string; until: Date }[] {
  const at9 = (d: Date) => {
    const x = new Date(d)
    x.setHours(9, 0, 0, 0)
    return x
  }
  const tomorrow = at9(new Date(now.getFullYear(), now.getMonth(), now.getDate() + 1))
  const daysToMonday = ((8 - now.getDay()) % 7) || 7
  const monday = at9(new Date(now.getFullYear(), now.getMonth(), now.getDate() + daysToMonday))
  return [
    { label: 'Later today', until: new Date(now.getTime() + 3 * 3600_000) },
    { label: 'Tomorrow', until: tomorrow },
    { label: 'Next week', until: monday },
  ]
}
