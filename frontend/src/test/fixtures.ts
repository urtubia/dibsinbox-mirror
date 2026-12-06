import { MAYA } from '@/test/api'

const base = {
  state: 'received', via: 'email', contact_id: 'k1', oauth_client_id: null, cc: [],
  subject: 'Order late', message_id_header: null, error: null, sent_at: null,
  updated_at: '2026-12-05T10:00:00Z', attachments: [],
}

export const detail = {
  id: 'c1', number: 7, subject: 'Order late', preview: '', status: 'open',
  mailbox: { id: 'm1', name: 'Support' }, assignee: MAYA,
  contact: { id: 'k1', email: 'casey@example.com', name: 'Casey' },
  tags: [{ id: 't1', name: 'vip', color: 'red' }],
  app_names: { claude: 'Claude' } as Record<string, string>,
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

export function conversationApi(extra: Record<string, unknown> = {}) {
  return {
    'GET /api/me': { user: MAYA, can_create_workspace: true, workspaces: [{ id: 'w1', name: 'Acme', slug: 'acme', mcp_send_enabled: false, role: 'owner' }] },
    'GET /api/w/w1/conversations/7': detail,
    'GET /api/w/w1/members': [{ user: MAYA, role: 'owner', created_at: '2026-01-01T00:00:00Z' }],
    'GET /api/w/w1/conversations': { items: [], next_cursor: null },
    'GET /api/w/w1/conversations/counts': {
      mine: 0, unassigned: 0, assigned: 0, open: 0, pending: 0, snoozed: 0, spam: 0, mailboxes: {},
    },
    'GET /api/w/w1/mailboxes': [],
    'GET /api/w/w1/tags': [],
    'GET /api/w/w1/saved-replies': [],
    ...extra,
  }
}
