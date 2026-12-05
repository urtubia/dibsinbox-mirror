import { screen, within } from '@testing-library/react'
import { afterEach } from 'vitest'

import { ACME, MAYA, mockApi } from '@/test/api'
import { renderApp } from '@/test/render'

afterEach(() => vi.unstubAllGlobals())

const base = {
  state: 'received', via: 'email', contact_id: 'k1', oauth_client_id: null, cc: [],
  subject: 'Order late', message_id_header: null, error: null, sent_at: null,
  updated_at: '2026-12-05T10:00:00Z', attachments: [],
}

const detail = {
  id: 'c1', number: 7, subject: 'Order late', preview: '', status: 'open',
  mailbox: { id: 'm1', name: 'Support' }, assignee: MAYA,
  contact: { id: 'k1', email: 'casey@example.com', name: 'Casey' },
  tags: [{ id: 't1', name: 'vip', color: 'red' }],
  last_message_at: '2026-12-05T10:00:00Z', snoozed_until: null, closed_at: null,
  created_at: '2026-12-05T09:00:00Z',
  messages: [
    {
      ...base, id: 'm1', kind: 'inbound', author_user_id: null,
      from: { email: 'casey@example.com', name: 'Casey' }, to: [],
      body_html: '<p>Where is my order?</p><script>alert(1)</script>',
      body_text: 'Where is my order?', body_stripped: 'Where is my order?',
      created_at: '2026-12-05T09:00:00Z',
      attachments: [{ id: 'a1', filename: 'receipt.pdf', content_type: 'application/pdf', size: 2048, content_id: null }],
    },
    {
      ...base, id: 'm2', kind: 'note', state: 'sent', via: 'web', author_user_id: 'u1',
      from: null, to: [], body_html: '', body_text: 'Checked the warehouse',
      body_stripped: '', created_at: '2026-12-05T09:30:00Z',
    },
    {
      ...base, id: 'm3', kind: 'reply', state: 'draft', via: 'mcp', author_user_id: 'u1',
      oauth_client_id: 'claude', from: null, to: [{ email: 'casey@example.com', name: 'Casey' }],
      body_html: '', body_text: 'It ships today.', body_stripped: '',
      created_at: '2026-12-05T09:40:00Z',
    },
  ],
  activity: [
    {
      id: 'e1', conversation_id: 'c1', actor_user_id: 'u1', actor_kind: 'user',
      oauth_client_id: null, action: 'conversation.assigned',
      data: { from: null, to: 'u1', self: true }, created_at: '2026-12-05T09:10:00Z',
    },
  ],
}

test('shows the thread: email in a sandboxed frame, notes, drafts and events', async () => {
  mockApi({
    'GET /api/me': { user: MAYA, workspaces: [ACME] },
    'GET /api/w/w1/conversations/7': detail,
    'GET /api/w/w1/members': [{ user: MAYA, role: 'owner', created_at: '2026-01-01T00:00:00Z' }],
    'GET /api/w/w1/conversations': { items: [], next_cursor: null },
    'GET /api/w/w1/conversations/counts': {
      mine: 0, unassigned: 0, assigned: 0, open: 0, pending: 0, snoozed: 0, spam: 0, mailboxes: {},
    },
    'GET /api/w/w1/mailboxes': [],
    'GET /api/w/w1/tags': [],
  })
  renderApp('/w/w1/c/7')
  expect(await screen.findByRole('heading', { name: 'Order late' })).toBeInTheDocument()
  const timeline = screen.getByRole('list', { name: 'Timeline' })

  const frame = within(timeline).getByTitle('Email content') as HTMLIFrameElement
  expect(frame.getAttribute('sandbox')).not.toContain('allow-scripts')
  expect(frame.getAttribute('srcdoc')).toContain('Where is my order?')
  expect(frame.getAttribute('srcdoc')).not.toContain('<script>')

  expect(within(timeline).getByText('receipt.pdf').closest('a')).toHaveAttribute(
    'href',
    '/api/w/w1/attachments/a1?download=true',
  )
  const note = within(timeline).getByRole('article', { name: 'Note' })
  expect(within(note).getByText('Checked the warehouse')).toBeInTheDocument()
  const draft = within(timeline).getByRole('article', { name: 'Draft' })
  expect(within(draft).getByText('Maya via connected app')).toBeInTheDocument()
  expect(within(draft).getByText('Draft reply — not sent')).toBeInTheDocument()
  expect(await within(timeline).findByText(/Maya assigned it to themselves/)).toBeInTheDocument()
})
