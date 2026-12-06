import { screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach } from 'vitest'

import { relativeTime } from '@/lib/inbox'
import { ACME, MAYA, mockApi } from '@/test/api'
import { renderApp } from '@/test/render'

afterEach(() => vi.unstubAllGlobals())

const SUPPORT = { id: 'm1', name: 'Support' }
const conv = (n: number, extra: object = {}) => ({
  id: `c${n}`,
  number: n,
  subject: `Subject ${n}`,
  preview: `Preview ${n}`,
  status: 'open',
  mailbox: SUPPORT,
  assignee: null,
  contact: { id: 'k', email: `c${n}@example.com`, name: `Customer ${n}` },
  tags: [],
  last_message_at: new Date().toISOString(),
  snoozed_until: null,
  closed_at: null,
  created_at: new Date().toISOString(),
  ...extra,
})

function inboxApi(extra: Record<string, unknown> = {}) {
  return mockApi({
    'GET /api/me': { user: MAYA, workspaces: [ACME] },
    'GET /api/w/w1/conversations/counts': {
      mine: 1, unassigned: 2, assigned: 1, open: 3, pending: 0, snoozed: 0, spam: 0,
      mailboxes: { m1: 3 },
    },
    'GET /api/w/w1/mailboxes': [SUPPORT],
    'GET /api/w/w1/tags': [{ id: 't1', name: 'vip', color: 'red', conversation_count: 1 }],
    'GET /api/w/w1/conversations': (_req: Request, url: URL) => ({
      items:
        url.searchParams.get('queue') === 'mine'
          ? [conv(3, { assignee: MAYA })]
          : [conv(3, { assignee: MAYA, tags: [{ id: 't1', name: 'vip', color: 'red' }] }), conv(2), conv(1)],
      next_cursor: null,
    }),
    ...extra,
  })
}

test('lists conversations with folders, counts and tags', async () => {
  const calls = inboxApi()
  renderApp('/w/w1')
  const list = await screen.findByLabelText('Conversations')
  expect(await within(list).findByText('Customer 3')).toBeInTheDocument()
  expect(within(list).getByText('Subject 2')).toBeInTheDocument()
  expect(within(list).getByText('vip')).toBeInTheDocument()
  const nav = screen.getByRole('navigation', { name: 'Inbox' })
  expect(await within(nav).findByText('3')).toBeInTheDocument() // open count on Inbox

  await userEvent.click(within(nav).getByRole('link', { name: /Mine/ }))
  await waitFor(() => expect(within(list).queryByText('Customer 2')).not.toBeInTheDocument())
  const listCall = calls.filter((r) => r.url.includes('/conversations?')).at(-1)!
  expect(new URL(listCall.url).searchParams.get('queue')).toBe('mine')
  expect(screen.getByRole('heading', { name: 'Mine' })).toBeInTheDocument()
})

test('search uses the search endpoint and shows results', async () => {
  const calls = inboxApi({
    'GET /api/w/w1/search': { items: [conv(7, { subject: 'Refund please' })], has_more: false },
  })
  renderApp('/w/w1')
  await userEvent.type(await screen.findByLabelText('Search conversations'), 'refund{Enter}')
  expect(await screen.findByText('Refund please')).toBeInTheDocument()
  const req = calls.find((r) => r.url.includes('/search?'))!
  expect(new URL(req.url).searchParams.get('q')).toBe('refund')
  expect(screen.getByRole('heading', { name: 'Search: “refund”' })).toBeInTheDocument()
})

test('opening a conversation keeps the list filters', async () => {
  inboxApi()
  const { router } = renderApp('/w/w1?folder=mine')
  await userEvent.click(await screen.findByText('Subject 3'))
  await waitFor(() => expect(router.state.location.pathname).toBe('/w/w1/c/3'))
  expect(router.state.location.search).toEqual({ folder: 'mine' })
})

test('relative time', () => {
  const now = new Date('2026-12-05T12:00:00')
  expect(relativeTime('2026-12-05T11:59:30', now)).toBe('now')
  expect(relativeTime('2026-12-05T11:15:00', now)).toBe('45m')
  expect(relativeTime('2026-12-05T08:00:00', now)).toBe('4h')
  expect(relativeTime('2026-12-04T20:00:00', now)).toBe('Yesterday')
  expect(relativeTime('2025-03-04T20:00:00', now)).toMatch(/2025/)
})

test('small screens: the menu button opens the sidebar as a drawer that closes on navigation', async () => {
  inboxApi()
  renderApp('/w/w1')
  await screen.findByLabelText('Conversations')
  expect(screen.queryByRole('dialog')).not.toBeInTheDocument()

  await userEvent.click(screen.getByRole('button', { name: 'Open menu' }))
  const drawer = await screen.findByRole('dialog', { name: 'Menu' })
  await userEvent.click(within(drawer).getByRole('link', { name: /Mine/ }))
  await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument())
})

test('small screens show the list or the open conversation, not both', async () => {
  inboxApi()
  const { router } = renderApp('/w/w1')
  const list = await screen.findByLabelText('Conversations')
  const listPane = list.closest('section')!
  expect(listPane).toHaveClass('flex')
  expect(listPane).not.toHaveClass('hidden')

  await router.navigate({ to: '/w/$workspaceId/c/$number', params: { workspaceId: 'w1', number: '3' } })
  await waitFor(() => expect(listPane).toHaveClass('hidden'))
  expect(listPane).toHaveClass('md:flex') // both panes again from md up
})
