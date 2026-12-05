import { queryOptions, useMutation, useQueryClient } from '@tanstack/react-query'
import { toast } from 'sonner'

import { authConfig, listGrants, listInvites, listSavedReplies, type Role } from '@/api/client'
import { wsKey } from '@/lib/inbox'
import { meQuery, useMe } from '@/lib/session'

export const invitesQuery = (workspaceId: string) =>
  queryOptions({
    queryKey: [...wsKey(workspaceId), 'invites'],
    queryFn: async () => (await listInvites({ path: { workspace_id: workspaceId } })).data,
  })

export const allSavedRepliesQuery = (workspaceId: string) =>
  queryOptions({
    queryKey: [...wsKey(workspaceId), 'saved-replies', 'all'],
    queryFn: async () => (await listSavedReplies({ path: { workspace_id: workspaceId } })).data,
  })

export const grantsQuery = queryOptions({
  queryKey: ['grants'],
  queryFn: async () => (await listGrants()).data,
})

export const authConfigQuery = queryOptions({
  queryKey: ['auth-config'],
  queryFn: async () => (await authConfig()).data,
  staleTime: Infinity,
})

/** What a connected app may do, in plain words (OAuth scopes). */
export const SCOPE_LABELS: Record<string, string> = {
  'inbox:read': 'Read conversations, messages, contacts and tags',
  'inbox:write': 'Assign, change status, tag, add notes and write drafts',
  'inbox:send': 'Send email replies on your behalf',
  offline_access: 'Stay connected without signing in again',
}

const RANK: Record<Role, number> = { member: 0, admin: 1, owner: 2 }

export function useWorkspaceRole(workspaceId: string) {
  const me = useMe()
  const role = me.workspaces.find((w) => w.id === workspaceId)?.role ?? 'member'
  return { role, isAdmin: RANK[role] >= RANK.admin, isOwner: role === 'owner', me }
}

export const ROLE_LABELS: Record<Role, string> = {
  owner: 'Owner',
  admin: 'Admin',
  member: 'Member',
}

export const ROLE_HELP: Record<Role, string> = {
  owner: 'Everything, including managing owners',
  admin: 'Manage mailboxes, members, tags and settings',
  member: 'Work on conversations',
}

/**
 * A settings change: shows a toast on success or failure and refreshes the workspace's
 * data (and `/api/me`, whose workspace list carries names and roles).
 */
export function useSettingsMutation<V = void, R = unknown>(
  workspaceId: string,
  fn: (vars: V) => Promise<R>,
  opts: { success?: string | ((result: R, vars: V) => string); onSuccess?: (result: R) => void } = {},
) {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: fn,
    onSuccess: (result, vars) => {
      const msg = typeof opts.success === 'function' ? opts.success(result, vars) : opts.success
      if (msg) toast.success(msg)
      opts.onSuccess?.(result)
    },
    onError: (e: Error) => toast.error(e.message),
    onSettled: () => {
      queryClient.invalidateQueries({ queryKey: wsKey(workspaceId) })
      queryClient.invalidateQueries({ queryKey: meQuery.queryKey })
      queryClient.invalidateQueries({ queryKey: grantsQuery.queryKey })
    },
  })
}
