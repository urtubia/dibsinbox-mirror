import { createContext, useContext, useEffect, useSyncExternalStore } from 'react'

import type { PresenceState, PresenceUser, RealtimeClient } from '@/lib/realtime'

export const RealtimeContext = createContext<RealtimeClient | null>(null)

const NONE: PresenceUser[] = []
const noop = () => () => {}

/** Teammates on a conversation (excluding `myUserId`), live. */
export function usePresence(conversationId: string, myUserId: string): PresenceUser[] {
  const client = useContext(RealtimeContext)
  const users = useSyncExternalStore(
    client?.subscribe ?? noop,
    () => client?.getPresence(conversationId) ?? NONE,
  )
  return users === NONE ? NONE : users.filter((u) => u.user_id !== myUserId)
}

/** Tell teammates this tab is viewing / replying on a conversation while mounted. */
export function useReportPresence(conversationId: string, state: PresenceState) {
  const client = useContext(RealtimeContext)
  useEffect(() => {
    client?.setPresence(conversationId, state)
  }, [client, conversationId, state])
  useEffect(() => () => client?.setPresence(conversationId, null), [client, conversationId])
}
