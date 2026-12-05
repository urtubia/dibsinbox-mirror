import { screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach } from 'vitest'

import { ACME, MAYA, mockApi } from '@/test/api'
import { renderApp } from '@/test/render'

afterEach(() => vi.unstubAllGlobals())

const SAM = { id: 'u2', email: 'sam@acme.example', name: 'Sam', avatar_url: null }
const SUPPORT = {
  id: 'm1',
  name: 'Support',
  inbound_address: 'acme-support@in.example.test',
  from_name: 'Acme',
  from_address: 'support@acme.example',
  signature: '',
  sending_domain_verified: true,
}

function api(role: 'owner' | 'member', extra: Record<string, unknown> = {}) {
  return mockApi({
    'GET /api/me': { user: MAYA, workspaces: [{ ...ACME, role }] },
    'GET /api/w/w1/conversations/counts': {
      mine: 0, unassigned: 0, assigned: 0, open: 0, pending: 0, snoozed: 0, spam: 0, mailboxes: {},
    },
    'GET /api/w/w1/mailboxes': [SUPPORT],
    'GET /api/w/w1/tags': [{ id: 't1', name: 'vip', color: 'red', conversation_count: 2 }],
    'GET /api/w/w1/members': [
      { user: MAYA, role, created_at: '2026-01-01T00:00:00Z' },
      { user: SAM, role: 'member', created_at: '2026-01-01T00:00:00Z' },
    ],
    'GET /api/w/w1/invites': [],
    'GET /api/auth/config': { google_enabled: false, mcp_url: 'https://inbox.example.com/mcp' },
    'GET /api/oauth/grants': [
      {
        id: 'g1', client_id: 'claude', client_name: 'Claude', workspace_id: 'w1',
        scopes: ['inbox:read', 'inbox:write'], created_at: '2026-11-01T00:00:00Z', last_used_at: null,
      },
      {
        id: 'g2', client_id: 'other', client_name: 'Elsewhere', workspace_id: 'w2',
        scopes: ['inbox:read'], created_at: '2026-11-01T00:00:00Z', last_used_at: null,
      },
    ],
    ...extra,
  })
}

const body = async (calls: Request[], method: string, path: string) => {
  const req = calls.find((r) => r.method === method && new URL(r.url).pathname === path)
  return req ? req.clone().json() : undefined
}

test('admins invite people and change roles', async () => {
  const calls = api('owner', {
    'POST /api/w/w1/invites': { id: 'i1', email: 'new@acme.example', role: 'admin', created_at: '2026-12-01T00:00:00Z' },
    'PATCH /api/w/w1/members/u2': { user: SAM, role: 'admin', created_at: '2026-01-01T00:00:00Z' },
  })
  renderApp('/w/w1/settings/members')
  await userEvent.type(await screen.findByLabelText('Email'), 'new@acme.example')
  await userEvent.selectOptions(screen.getByLabelText('Role'), 'admin')
  await userEvent.click(screen.getByRole('button', { name: 'Send invitation' }))
  await waitFor(async () =>
    expect(await body(calls, 'POST', '/api/w/w1/invites')).toEqual({ email: 'new@acme.example', role: 'admin' }),
  )
  expect(await screen.findByText('Invitation sent to new@acme.example')).toBeInTheDocument()

  await userEvent.selectOptions(screen.getByLabelText('Role for Sam'), 'admin')
  await waitFor(async () =>
    expect(await body(calls, 'PATCH', '/api/w/w1/members/u2')).toEqual({ role: 'admin' }),
  )
  // You can't change your own role from here.
  expect(screen.queryByLabelText('Role for Maya')).not.toBeInTheDocument()
})

test('members see settings read-only', async () => {
  api('member')
  renderApp('/w/w1/settings/members')
  expect(await screen.findByText(/Only admins and owners can invite/)).toBeInTheDocument()
  expect(screen.queryByRole('button', { name: 'Send invitation' })).not.toBeInTheDocument()
  expect(screen.queryByLabelText('Role for Sam')).not.toBeInTheDocument()
})

test('mailboxes show the forwarding address and can be created', async () => {
  const calls = api('owner', { 'POST /api/w/w1/mailboxes': { ...SUPPORT, id: 'm2', name: 'Billing' } })
  renderApp('/w/w1/settings/mailboxes')
  expect(await screen.findByLabelText('Forwarding address')).toHaveTextContent('acme-support@in.example.test')
  await userEvent.click(screen.getByRole('button', { name: 'New mailbox' }))
  const form = screen.getByRole('region', { name: 'New mailbox' })
  await userEvent.type(within(form).getByLabelText('Mailbox name'), 'Billing')
  await userEvent.type(within(form).getByLabelText('Send replies from'), 'billing@acme.example')
  await userEvent.click(within(form).getByRole('button', { name: 'Create mailbox' }))
  await waitFor(async () =>
    expect(await body(calls, 'POST', '/api/w/w1/mailboxes')).toEqual({
      name: 'Billing', from_address: 'billing@acme.example', from_name: '', signature: '',
    }),
  )
})

test('connected apps: sending toggle, connector URL and disconnect', async () => {
  const calls = api('owner', {
    'PATCH /api/w/w1': { ...ACME, mcp_send_enabled: true },
    'DELETE /api/oauth/grants/g1': null,
  })
  renderApp('/w/w1/settings/connected-apps')
  expect(await screen.findByLabelText('Connector URL')).toHaveTextContent('https://inbox.example.com/mcp')

  await userEvent.click(screen.getByRole('switch', { name: 'Allow connected apps to send replies' }))
  await waitFor(async () =>
    expect(await body(calls, 'PATCH', '/api/w/w1')).toEqual({ mcp_send_enabled: true }),
  )

  // Only this workspace's connections are listed.
  expect(await screen.findByText('Claude')).toBeInTheDocument()
  expect(screen.queryByText('Elsewhere')).not.toBeInTheDocument()
  await userEvent.click(screen.getByRole('button', { name: 'Disconnect' }))
  const dialog = await screen.findByRole('dialog', { name: 'Disconnect Claude?' })
  await userEvent.click(within(dialog).getByRole('button', { name: 'Disconnect' }))
  await waitFor(() =>
    expect(calls.some((r) => r.method === 'DELETE' && r.url.endsWith('/api/oauth/grants/g1'))).toBe(true),
  )
})

test('members cannot flip the sending policy', async () => {
  api('member')
  renderApp('/w/w1/settings/connected-apps')
  expect(await screen.findByRole('switch', { name: 'Allow connected apps to send replies' })).toBeDisabled()
})

test('tags: create and delete with confirmation', async () => {
  const calls = api('owner', {
    'POST /api/w/w1/tags': { id: 't2', name: 'urgent', color: 'orange' },
    'DELETE /api/w/w1/tags/t1': null,
  })
  renderApp('/w/w1/settings/tags')
  await userEvent.type(await screen.findByLabelText('Name'), 'urgent')
  await userEvent.selectOptions(screen.getByLabelText('Color'), 'orange')
  await userEvent.click(screen.getByRole('button', { name: 'Create tag' }))
  await waitFor(async () =>
    expect(await body(calls, 'POST', '/api/w/w1/tags')).toEqual({ name: 'urgent', color: 'orange' }),
  )
  await userEvent.click(screen.getByRole('button', { name: 'Delete' }))
  await userEvent.click(
    within(await screen.findByRole('dialog')).getByRole('button', { name: 'Delete tag' }),
  )
  await waitFor(() => expect(calls.some((r) => r.method === 'DELETE')).toBe(true))
})
