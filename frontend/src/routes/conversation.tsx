import { useQuery } from '@tanstack/react-query'
import { getRouteApi, Link } from '@tanstack/react-router'
import { ChevronLeft, Paperclip, StickyNote } from 'lucide-react'
import { useEffect, useMemo, useRef, useState } from 'react'

import type { ActivityOut, AttachmentBrief, MessageOut } from '@/api/client'
import { Composer, type ComposerHandle } from '@/components/Composer'
import { ConversationActions } from '@/components/ConversationActions'
import { EmailFrame } from '@/components/EmailFrame'
import { hasQuotedHtml, hasQuotedText } from '@/lib/email'
import { TagChip } from '@/components/TagChip'
import { UserAvatar } from '@/components/UserAvatar'
import { Button } from '@/components/ui/button'
import {
  actorLabel,
  attachmentUrl,
  conversationQuery,
  describeActivity,
  findMyDraft,
  formatBytes,
  formatDateTime,
  memberNames,
} from '@/lib/conversation'
import { useHotkeys } from '@/hooks/useHotkeys'
import { usePresence } from '@/hooks/useRealtime'
import { useConversationActions } from '@/lib/actions'
import { membersQuery } from '@/lib/inbox'
import { describePresence, type PresenceUser } from '@/lib/realtime'
import { useMe } from '@/lib/session'
import { cn } from '@/lib/utils'

const route = getRouteApi('/_authed/w/$workspaceId/_inbox/c/$number')

const STATUS_STYLES: Record<string, string> = {
  open: 'bg-green-500/15 text-green-700 dark:text-green-300',
  pending: 'bg-yellow-500/20 text-yellow-800 dark:text-yellow-300',
  closed: 'bg-muted text-muted-foreground',
  spam: 'bg-red-500/15 text-red-700 dark:text-red-300',
}

export function StatusBadge({ status }: { status: string }) {
  return (
    <span className={cn('rounded px-1.5 py-0.5 text-xs font-medium capitalize', STATUS_STYLES[status])}>
      {status}
    </span>
  )
}

function Attachments({ items }: { items: AttachmentBrief[] }) {
  const { workspaceId } = route.useParams()
  const files = items.filter((a) => !a.content_id) // inline images are shown in the body
  if (files.length === 0) return null
  return (
    <ul className="mt-3 flex flex-wrap gap-2">
      {files.map((a) => (
        <li key={a.id}>
          <a
            href={attachmentUrl(workspaceId, a.id, true)}
            className="flex items-center gap-1.5 rounded-md border px-2 py-1 text-xs hover:bg-accent"
          >
            <Paperclip className="size-3.5" />
            <span className="max-w-48 truncate">{a.filename}</span>
            <span className="text-muted-foreground">{formatBytes(a.size)}</span>
          </a>
        </li>
      ))}
    </ul>
  )
}

function MessageBody({ m }: { m: MessageOut }) {
  const { workspaceId } = route.useParams()
  const [showQuoted, setShowQuoted] = useState(false)
  const cidUrls = useMemo(
    () =>
      Object.fromEntries(
        (m.attachments ?? [])
          .filter((a) => a.content_id)
          .map((a) => [a.content_id!.replace(/^<|>$/g, ''), attachmentUrl(workspaceId, a.id)]),
      ),
    [m.attachments, workspaceId],
  )
  const isInbound = m.kind === 'inbound'
  const html = isInbound && m.body_html.trim() ? m.body_html : null
  const quoted = html ? hasQuotedHtml(html) : hasQuotedText(m.body_text, m.body_stripped)

  return (
    <div>
      {html ? (
        <EmailFrame html={html} cidUrls={cidUrls} showQuoted={showQuoted} />
      ) : (
        <div className="text-sm whitespace-pre-wrap break-words">
          {isInbound && !showQuoted && m.body_stripped ? m.body_stripped : m.body_text}
        </div>
      )}
      {quoted && (
        <button
          type="button"
          className="mt-2 rounded bg-muted px-1.5 text-xs text-muted-foreground hover:bg-accent"
          onClick={() => setShowQuoted((v) => !v)}
          aria-expanded={showQuoted}
        >
          {showQuoted ? 'Hide quoted text' : '•••  Show quoted text'}
        </button>
      )}
      <Attachments items={m.attachments ?? []} />
    </div>
  )
}

function MessageCard({
  m,
  names,
  apps,
  onUseDraft,
}: {
  m: MessageOut
  names: Map<string, string>
  apps?: Record<string, string>
  onUseDraft?: (html: string) => void
}) {
  const author =
    m.kind === 'inbound'
      ? m.from?.name || m.from?.email || 'Customer'
      : actorLabel(names, m.author_user_id, m.oauth_client_id, apps)
  const isNote = m.kind === 'note'
  const isDraft = m.state === 'draft'
  const label = isNote
    ? 'Internal note'
    : isDraft
      ? 'Draft reply — not sent'
      : m.kind === 'reply'
        ? `Replied to ${m.to.map((a) => a.name || a.email).join(', ')}`
        : m.from?.email
  return (
    <article
      aria-label={isNote ? 'Note' : isDraft ? 'Draft' : 'Message'}
      className={cn(
        'rounded-lg border p-4',
        m.kind === 'reply' && !isDraft && 'border-primary/30 bg-primary/5',
        isNote && 'border-yellow-300 bg-yellow-50 dark:border-yellow-700/50 dark:bg-yellow-950/30',
        isDraft && 'border-dashed bg-muted/30',
        m.state === 'failed' && 'border-destructive/50',
      )}
    >
      <header className="mb-2 flex items-center gap-2">
        {isNote ? (
          <StickyNote className="size-5 text-yellow-600" />
        ) : (
          <UserAvatar name={author} />
        )}
        <div className="min-w-0 flex-1">
          <p className="truncate text-sm font-medium">{author}</p>
          <p className="truncate text-xs text-muted-foreground">{label}</p>
        </div>
        <time className="shrink-0 text-xs text-muted-foreground" dateTime={m.created_at}>
          {formatDateTime(m.sent_at ?? m.created_at)}
        </time>
      </header>
      <MessageBody m={m} />
      {m.state === 'failed' && (
        <p role="alert" className="mt-2 text-xs text-destructive">
          Not sent: {m.error ?? 'unknown error'}
        </p>
      )}
      {isDraft && onUseDraft && (
        <Button
          variant="outline"
          size="sm"
          className="mt-3"
          onClick={() => onUseDraft(m.body_html || m.body_text)}
        >
          Edit and send this draft
        </Button>
      )}
    </article>
  )
}

function PresenceBar({ users }: { users: PresenceUser[] }) {
  if (users.length === 0) return null
  const text = describePresence(users)
  return (
    <div className="ml-auto flex items-center gap-2" aria-live="polite">
      <div className="flex -space-x-1.5">
        {users.slice(0, 4).map((u) => (
          <span
            key={u.user_id}
            title={`${u.name} is ${u.state}`}
            className={cn(
              'rounded-full ring-2 ring-background',
              u.state === 'replying' && 'ring-amber-400',
            )}
          >
            <UserAvatar name={u.name} />
          </span>
        ))}
      </div>
      <span className="whitespace-nowrap">{text}</span>
    </div>
  )
}

type TimelineItem =
  | { kind: 'message'; at: string; message: MessageOut }
  | { kind: 'event'; at: string; activity: ActivityOut; text: string }

export function ConversationPage() {
  const { workspaceId, number } = route.useParams()
  const me = useMe()
  const composer = useRef<ComposerHandle>(null)
  const conv = useQuery(conversationQuery(workspaceId, number))
  const members = useQuery(membersQuery(workspaceId))
  const names = useMemo(() => memberNames(members.data), [members.data])
  const actions = useConversationActions(workspaceId, Number(number), me.user)
  const present = usePresence(conv.data?.id ?? '', me.user.id)

  useHotkeys(
    {
      a: () => {
        if (conv.data?.assignee?.id !== me.user.id) actions.assignMe.mutate({})
      },
      r: () => composer.current?.focus('reply'),
      n: () => composer.current?.focus('note'),
      c: () => {
        if (conv.data && conv.data.status !== 'closed') actions.changeStatus.mutate({ status: 'closed' })
      },
    },
    conv.isSuccess,
  )

  const timeline = useMemo<TimelineItem[]>(() => {
    if (!conv.data) return []
    const mine = findMyDraft(conv.data, me.user.id)
    const items: TimelineItem[] = conv.data.messages
      .filter((m) => m.id !== mine?.id) // my own draft lives in the composer
      .map((m) => ({ kind: 'message', at: m.created_at, message: m }))
    for (const a of conv.data.activity) {
      const text = describeActivity(a, names, conv.data.app_names)
      if (text) items.push({ kind: 'event', at: a.created_at, activity: a, text })
    }
    return items.sort((x, y) => x.at.localeCompare(y.at))
  }, [conv.data, names, me.user.id])

  // Follow new items (e.g. a teammate's note arriving live) when already at the bottom.
  const list = useRef<HTMLOListElement>(null)
  const atBottom = useRef(true)
  useEffect(() => {
    const el = list.current
    if (el && atBottom.current) el.scrollTop = el.scrollHeight
  }, [timeline.length])

  if (conv.isPending) return <p className="p-6 text-sm text-muted-foreground">Loading…</p>
  if (conv.isError) {
    return (
      <p role="alert" className="p-6 text-sm text-destructive">
        {conv.error.message}
      </p>
    )
  }
  const c = conv.data
  return (
    <div className="flex min-h-0 flex-1 flex-col">
      <header className="flex flex-col gap-1 border-b px-4 py-3 md:px-6 md:py-4">
        <div className="flex flex-wrap items-center gap-x-2 gap-y-1 text-xs text-muted-foreground">
          {/* Small screens show the list or the conversation, so give a way back. */}
          <Link
            to="/w/$workspaceId"
            params={{ workspaceId }}
            search={(prev) => prev}
            aria-label="Back to conversations"
            className="-my-2 -ml-2 flex size-9 items-center justify-center rounded-md text-foreground hover:bg-accent md:hidden"
          >
            <ChevronLeft className="size-5" />
          </Link>
          <span>#{c.number}</span>
          <span>·</span>
          <span>{c.mailbox.name}</span>
          <StatusBadge status={c.status} />
          {c.snoozed_until && <span>Snoozed until {formatDateTime(c.snoozed_until)}</span>}
          <PresenceBar users={present} />
        </div>
        <div className="flex flex-wrap items-start justify-between gap-3">
          <h1 className="min-w-0 text-lg font-semibold">{c.subject || '(no subject)'}</h1>
          <ConversationActions c={c} actions={actions} workspaceId={workspaceId} />
        </div>
        <div className="flex flex-wrap items-center gap-2 text-sm text-muted-foreground">
          {c.contact && (
            <span>
              {c.contact.name ? `${c.contact.name} · ` : ''}
              {c.contact.email}
            </span>
          )}
          <span>·</span>
          <span>{c.assignee ? `Assigned to ${c.assignee.name || c.assignee.email}` : 'Unassigned'}</span>
          {c.tags.map((t) => (
            <TagChip key={t.id} name={t.name} color={t.color} />
          ))}
        </div>
      </header>
      <ol
        ref={list}
        onScroll={(e) => {
          const el = e.currentTarget
          atBottom.current = el.scrollHeight - el.scrollTop - el.clientHeight < 48
        }}
        className="flex flex-1 flex-col gap-3 overflow-y-auto px-3 py-3 md:px-6 md:py-4"
        aria-label="Timeline"
      >
        {timeline.map((item) =>
          item.kind === 'message' ? (
            <li key={item.message.id}>
              <MessageCard
                m={item.message}
                names={names}
                apps={conv.data.app_names}
                onUseDraft={
                  item.message.state === 'draft'
                    ? (html) => composer.current?.load(html)
                    : undefined
                }
              />
            </li>
          ) : (
            <li
              key={item.activity.id}
              className="flex items-center gap-2 px-1 text-xs text-muted-foreground"
            >
              <span className="h-px flex-1 bg-border" />
              <span>
                {item.text} · {formatDateTime(item.at)}
              </span>
              <span className="h-px flex-1 bg-border" />
            </li>
          ),
        )}
      </ol>
      {/* Remount per conversation so the composer starts from that conversation's draft. */}
      <Composer key={c.id} ref={composer} workspaceId={workspaceId} conversation={c} />
    </div>
  )
}
