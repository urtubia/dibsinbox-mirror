import { useInfiniteQuery, useQuery } from '@tanstack/react-query'
import { getRouteApi, Link, Outlet, useNavigate, useParams } from '@tanstack/react-router'
import { Search, X } from 'lucide-react'
import { useRef, useState } from 'react'

import type { ConversationSummary } from '@/api/client'
import { TagChip } from '@/components/TagChip'
import { UserAvatar } from '@/components/UserAvatar'
import { useHotkeys } from '@/hooks/useHotkeys'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import {
  conversationsQuery,
  FOLDER_LABELS,
  mailboxesQuery,
  relativeTime,
  searchQuery,
} from '@/lib/inbox'
import { cn } from '@/lib/utils'

const route = getRouteApi('/_authed/w/$workspaceId/_inbox')

function ConversationRow({ c, active }: { c: ConversationSummary; active: boolean }) {
  const { workspaceId } = route.useParams()
  const who = c.contact ? c.contact.name || c.contact.email : 'Unknown sender'
  return (
    <Link
      to="/w/$workspaceId/c/$number"
      params={{ workspaceId, number: String(c.number) }}
      search={(prev) => prev}
      data-conversation={c.number}
      data-open={active || undefined}
      className={cn(
        'block border-b px-4 py-3 outline-none hover:bg-accent/60 focus-visible:bg-accent focus-visible:shadow-[inset_3px_0_0_var(--color-primary)]',
        active && 'bg-accent',
      )}
    >
      <div className="flex items-center gap-2">
        <span className="flex-1 truncate text-sm font-medium">{who}</span>
        <time className="shrink-0 text-xs text-muted-foreground" dateTime={c.last_message_at}>
          {relativeTime(c.last_message_at)}
        </time>
      </div>
      <div className="mt-0.5 flex items-center gap-2">
        <span className="flex-1 truncate text-sm">{c.subject || '(no subject)'}</span>
        {c.assignee ? (
          <UserAvatar
            name={c.assignee.name || c.assignee.email}
            url={c.assignee.avatar_url}
            className="size-5"
          />
        ) : null}
      </div>
      <p className="mt-0.5 line-clamp-2 text-xs text-muted-foreground">{c.preview}</p>
      {c.tags.length > 0 && (
        <div className="mt-1.5 flex flex-wrap gap-1">
          {c.tags.map((t) => (
            <TagChip key={t.id} name={t.name} color={t.color} />
          ))}
        </div>
      )}
    </Link>
  )
}

/** Remounted (via key) when the URL's query changes, so the input follows navigation. */
function SearchBox() {
  const search = route.useSearch()
  const navigate = useNavigate()
  const [value, setValue] = useState(search.q ?? '')
  const submit = (q: string) =>
    navigate({ to: '.', search: (prev) => ({ ...prev, q: q.trim() || undefined }) })
  return (
    <form
      role="search"
      className="relative"
      onSubmit={(e) => {
        e.preventDefault()
        submit(value)
      }}
    >
      <Search className="pointer-events-none absolute top-2.5 left-2.5 size-4 text-muted-foreground" />
      <Input
        id="inbox-search"
        aria-label="Search conversations"
        placeholder="Search"
        className="pl-8"
        value={value}
        onChange={(e) => setValue(e.target.value)}
        onKeyDown={(e) => {
          if (e.key === 'Escape') {
            setValue('')
            submit('')
            e.currentTarget.blur()
          }
        }}
      />
      {search.q && (
        <button
          type="button"
          aria-label="Clear search"
          className="absolute top-2 right-2 rounded p-0.5 text-muted-foreground hover:bg-accent"
          onClick={() => submit('')}
        >
          <X className="size-4" />
        </button>
      )}
    </form>
  )
}

function ListHeading() {
  const { workspaceId } = route.useParams()
  const search = route.useSearch()
  const mailboxes = useQuery(mailboxesQuery(workspaceId))
  const parts: string[] = [search.q ? `Search: “${search.q}”` : FOLDER_LABELS[search.folder ?? 'inbox']]
  if (search.mailbox) {
    parts.push(mailboxes.data?.find((m) => m.id === search.mailbox)?.name ?? 'Mailbox')
  }
  if (search.tag) parts.push(`#${search.tag}`)
  return <h1 className="truncate text-sm font-medium">{parts.join(' · ')}</h1>
}

function useConversationList() {
  const { workspaceId } = route.useParams()
  const search = route.useSearch()
  const searching = Boolean(search.q)
  const list = useInfiniteQuery({ ...conversationsQuery(workspaceId, search), enabled: !searching })
  const found = useQuery(searchQuery(workspaceId, search))
  if (searching) {
    return {
      items: found.data?.items ?? [],
      isPending: found.isPending,
      error: found.error,
      hasMore: false,
      loadMore: undefined,
      loadingMore: false,
    }
  }
  return {
    items: list.data?.pages.flatMap((p) => p.items) ?? [],
    isPending: list.isPending,
    error: list.error,
    hasMore: list.hasNextPage,
    loadMore: () => list.fetchNextPage(),
    loadingMore: list.isFetchingNextPage,
  }
}

/** Middle pane: the conversation list for the current folder / filter / search. */
/** Rows in the list, in order; the one with focus (or the open one) is the cursor. */
function moveInList(listEl: HTMLElement | null, step: 1 | -1) {
  if (!listEl) return
  const rows = Array.from(listEl.querySelectorAll<HTMLAnchorElement>('a[data-conversation]'))
  if (rows.length === 0) return
  const focused = rows.indexOf(document.activeElement as HTMLAnchorElement)
  const current = focused >= 0 ? focused : rows.findIndex((r) => r.dataset.open !== undefined)
  const next = current < 0 ? (step === 1 ? 0 : rows.length - 1) : current + step
  const row = rows[Math.max(0, Math.min(rows.length - 1, next))]
  row.focus()
  row.scrollIntoView?.({ block: 'nearest' })
}

export function InboxLayout() {
  const params = useParams({ strict: false })
  const search = route.useSearch()
  const { items, isPending, error, hasMore, loadMore, loadingMore } = useConversationList()
  const listRef = useRef<HTMLDivElement>(null)
  useHotkeys({
    j: () => moveInList(listRef.current, 1),
    k: () => moveInList(listRef.current, -1),
    o: () => {
      const el = document.activeElement
      if (el instanceof HTMLAnchorElement && el.dataset.conversation) el.click()
    },
    '/': () => document.getElementById('inbox-search')?.focus(),
  })
  // Small screens show one pane at a time: the list, or the open conversation.
  const open = Boolean(params.number)
  return (
    <div className="flex min-w-0 flex-1">
      <section
        className={cn(
          'w-full min-w-0 flex-col md:flex md:w-80 md:shrink-0 md:border-r lg:w-96',
          open ? 'hidden' : 'flex',
        )}
      >
        <div className="flex flex-col gap-3 border-b p-3">
          <SearchBox key={search.q ?? ''} />
          <ListHeading />
        </div>
        <div ref={listRef} className="flex-1 overflow-y-auto" aria-label="Conversations">
          {isPending ? (
            <p className="p-4 text-sm text-muted-foreground">Loading…</p>
          ) : error ? (
            <p role="alert" className="p-4 text-sm text-destructive">
              {error.message}
            </p>
          ) : items.length === 0 ? (
            <p className="p-4 text-sm text-muted-foreground">No conversations here.</p>
          ) : (
            <>
              {items.map((c) => (
                <ConversationRow key={c.id} c={c} active={params.number === String(c.number)} />
              ))}
              {hasMore && (
                <div className="p-3">
                  <Button variant="ghost" className="w-full" disabled={loadingMore} onClick={loadMore}>
                    {loadingMore ? 'Loading…' : 'Load more'}
                  </Button>
                </div>
              )}
            </>
          )}
        </div>
      </section>
      <section className={cn('min-w-0 flex-1 flex-col md:flex', open ? 'flex' : 'hidden')}>
        <Outlet />
      </section>
    </div>
  )
}

export function NoConversationSelected() {
  return (
    <div className="flex flex-1 items-center justify-center text-sm text-muted-foreground">
      Select a conversation
    </div>
  )
}
