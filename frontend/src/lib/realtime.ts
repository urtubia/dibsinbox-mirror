/**
 * Live updates over the workspace WebSocket (`/api/w/{id}/realtime`).
 *
 * - Domain events ("conversation.updated", "message.created", …) mark the workspace's
 *   queries stale; active ones refetch. Events are batched so a burst costs one refetch.
 * - Presence: this tab reports what it is doing on one conversation ("viewing" or
 *   "replying"); the server answers with who is on that conversation.
 * - Heartbeats keep presence alive; the socket reconnects with backoff and, on reconnect,
 *   refetches everything (events may have been missed) and re-sends presence.
 */
import type { QueryClient } from '@tanstack/react-query'

import { wsKey } from '@/lib/inbox'
import { meQuery } from '@/lib/session'

export type PresenceState = 'viewing' | 'replying'
export type PresenceUser = { user_id: string; name: string; state: PresenceState }

type ServerMessage =
  | { type: 'ready' }
  | { type: 'pong' }
  | { type: 'error'; message: string }
  | { type: 'presence'; conversation_id: string; users: PresenceUser[]; collision: boolean }
  | { type: string; conversation_id?: string }

const HEARTBEAT_MS = 15_000
const BATCH_MS = 300
const MAX_BACKOFF_MS = 30_000
const ACCOUNT_EVENTS = new Set(['workspace.updated', 'members.updated'])
const EMPTY: PresenceUser[] = []

export function realtimeUrl(workspaceId: string) {
  const { protocol, host } = window.location
  return `${protocol === 'https:' ? 'wss' : 'ws'}://${host}/api/w/${workspaceId}/realtime`
}

export class RealtimeClient {
  private socket: WebSocket | null = null
  private closed = false
  private attempts = 0
  private heartbeat: ReturnType<typeof setInterval> | undefined
  private retry: ReturnType<typeof setTimeout> | undefined
  private batch: ReturnType<typeof setTimeout> | undefined
  private refreshAccount = false
  private presence = new Map<string, PresenceUser[]>()
  private listeners = new Set<() => void>()
  private mine: { conversationId: string; state: PresenceState } | null = null

  private workspaceId: string
  private queryClient: QueryClient

  constructor(workspaceId: string, queryClient: QueryClient) {
    this.workspaceId = workspaceId
    this.queryClient = queryClient
  }

  start() {
    this.closed = false
    this.open()
  }

  stop() {
    this.closed = true
    clearInterval(this.heartbeat)
    clearTimeout(this.retry)
    clearTimeout(this.batch)
    this.socket?.close()
    this.socket = null
  }

  // ------------------------------------------------------------------ presence

  /** Report what this tab is doing on a conversation; `null` = left it. */
  setPresence(conversationId: string, state: PresenceState | null) {
    if (state === null) {
      if (this.mine?.conversationId !== conversationId) return
      this.mine = null
    } else {
      this.mine = { conversationId, state }
    }
    this.send({ type: 'presence', conversation_id: conversationId, state })
  }

  getPresence(conversationId: string): PresenceUser[] {
    return this.presence.get(conversationId) ?? EMPTY
  }

  subscribe = (listener: () => void) => {
    this.listeners.add(listener)
    return () => this.listeners.delete(listener)
  }

  // ------------------------------------------------------------------ socket

  private open() {
    const socket = new WebSocket(realtimeUrl(this.workspaceId))
    this.socket = socket
    socket.onopen = () => {
      const reconnect = this.attempts > 0
      this.attempts = 0
      if (this.mine) {
        this.send({ type: 'presence', conversation_id: this.mine.conversationId, state: this.mine.state })
      }
      clearInterval(this.heartbeat)
      this.heartbeat = setInterval(() => this.send({ type: 'ping' }), HEARTBEAT_MS)
      if (reconnect) this.queryClient.invalidateQueries({ queryKey: wsKey(this.workspaceId) })
    }
    socket.onmessage = (e) => {
      try {
        this.handle(JSON.parse(String(e.data)) as ServerMessage)
      } catch {
        // ignore malformed frames
      }
    }
    socket.onclose = () => {
      clearInterval(this.heartbeat)
      if (this.socket !== socket || this.closed) return
      this.socket = null
      if (this.presence.size) {
        this.presence.clear()
        this.notify()
      }
      const delay = Math.min(MAX_BACKOFF_MS, 1000 * 2 ** this.attempts) * (0.5 + Math.random() / 2)
      this.attempts += 1
      this.retry = setTimeout(() => this.open(), delay)
    }
  }

  private send(message: object) {
    if (this.socket?.readyState === WebSocket.OPEN) this.socket.send(JSON.stringify(message))
  }

  private handle(msg: ServerMessage) {
    if (msg.type === 'ready' || msg.type === 'pong' || msg.type === 'error') return
    if (msg.type === 'presence' && 'users' in msg) {
      this.presence.set(msg.conversation_id, msg.users)
      this.notify()
      return
    }
    if (ACCOUNT_EVENTS.has(msg.type)) this.refreshAccount = true
    this.schedule()
  }

  private schedule() {
    if (this.batch) return
    this.batch = setTimeout(() => {
      this.batch = undefined
      this.queryClient.invalidateQueries({ queryKey: wsKey(this.workspaceId) })
      if (this.refreshAccount) {
        this.refreshAccount = false
        this.queryClient.invalidateQueries({ queryKey: meQuery.queryKey })
      }
    }, BATCH_MS)
  }

  private notify() {
    for (const l of this.listeners) l()
  }
}

export function describePresence(users: PresenceUser[]) {
  const replying = users.filter((u) => u.state === 'replying').map((u) => u.name)
  const viewing = users.filter((u) => u.state === 'viewing').map((u) => u.name)
  const join = (names: string[]) =>
    names.length <= 2 ? names.join(' and ') : `${names.slice(0, -1).join(', ')} and ${names.at(-1)}`
  const parts: string[] = []
  if (replying.length) parts.push(`${join(replying)} ${replying.length > 1 ? 'are' : 'is'} replying`)
  if (viewing.length) parts.push(`${join(viewing)} ${viewing.length > 1 ? 'are' : 'is'} viewing`)
  return parts.join(' · ')
}
