import { screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, beforeEach } from 'vitest'

import { ACME, jsonError, MAYA, mockApi } from '@/test/api'
import { renderApp } from '@/test/render'

beforeEach(() => localStorage.clear())
afterEach(() => vi.unstubAllGlobals())

test('signed-out users are sent to login, keeping where they were going', async () => {
  mockApi({
    'GET /api/me': () => jsonError(401, 'Not signed in'),
    'GET /api/auth/config': { google_enabled: true },
  })
  const { router } = renderApp('/w/w1')
  expect(await screen.findByText('Sign in')).toBeInTheDocument()
  expect(router.state.location.pathname).toBe('/login')
  expect(router.state.location.search).toEqual({ next: '/w/w1' })
  expect(await screen.findByText('Continue with Google')).toBeInTheDocument()
})

test('requesting a magic link shows "check your inbox"', async () => {
  const calls = mockApi({
    'GET /api/me': () => jsonError(401, 'Not signed in'),
    'GET /api/auth/config': { google_enabled: false },
    'POST /api/auth/magic-link': { status: 'sent' },
  })
  renderApp('/login')
  await userEvent.type(await screen.findByLabelText('Work email'), 'maya@acme.example')
  await userEvent.click(screen.getByRole('button', { name: 'Email me a sign-in link' }))
  expect(await screen.findByText('Check your inbox')).toBeInTheDocument()
  const req = calls.find((r) => r.url.endsWith('/api/auth/magic-link'))!
  expect(await req.json()).toEqual({ email: 'maya@acme.example', next: '/' })
})

test('signed-in users land in their workspace with the app shell', async () => {
  mockApi({ 'GET /api/me': { user: MAYA, workspaces: [ACME] } })
  const { router } = renderApp('/')
  expect(await screen.findByText('Acme')).toBeInTheDocument()
  expect(router.state.location.pathname).toBe('/w/w1')
  expect(screen.getAllByText('Dibs').length).toBeGreaterThan(0) // wordmark (sidebar + small-screen top bar)
  expect(localStorage.getItem('lastWorkspace')).toBe('w1')
})

test('users without a workspace are onboarded', async () => {
  let created = false
  const calls = mockApi({
    'GET /api/me': () => ({
      user: MAYA,
      can_create_workspace: true,
      workspaces: created ? [{ ...ACME, id: 'w9' }] : [],
    }),
    'POST /api/workspaces': () => {
      created = true
      return { ...ACME, id: 'w9' }
    },
    'POST /api/w/w9/mailboxes': { id: 'm1', name: 'Support' },
  })
  const { router } = renderApp('/')
  await userEvent.type(await screen.findByLabelText('Company or team name'), 'Acme')
  expect(screen.getByLabelText('Address customers write to')).toHaveValue('support@acme.example')
  await userEvent.click(screen.getByRole('button', { name: 'Create workspace' }))
  await waitFor(() => expect(calls.some((r) => r.url.endsWith('/api/w/w9/mailboxes'))).toBe(true))
  await waitFor(() => expect(router.state.location.pathname).toBe('/w/w9'))
})

test('users who may not create a workspace are told to ask for an invitation', async () => {
  let invited = false
  mockApi({
    'GET /api/me': () => ({
      user: MAYA,
      can_create_workspace: false,
      workspaces: invited ? [ACME] : [],
    }),
  })
  const { router } = renderApp('/')
  expect(await screen.findByText("You're not part of a workspace yet")).toBeInTheDocument()
  expect(screen.queryByLabelText('Company or team name')).not.toBeInTheDocument()
  expect(screen.getByRole('button', { name: 'Use a different email' })).toBeInTheDocument()

  invited = true
  await userEvent.click(screen.getByRole('button', { name: 'Check again' }))
  await waitFor(() => expect(router.state.location.pathname).toBe(`/w/${ACME.id}`))
})

test('a refused Google sign-in explains why', async () => {
  mockApi({ 'GET /api/auth/config': { google_enabled: true, mcp_url: '' } })
  renderApp('/login?error=not_invited')
  expect(await screen.findByRole('alert')).toHaveTextContent("This address isn't invited")
})

test('consent page shows the app, redirect host and workspace', async () => {
  mockApi({
    'GET /api/me': { user: MAYA, workspaces: [ACME] },
    'GET /api/oauth/consent': {
      client_id: 'c',
      client_name: 'Claude',
      client_uri: '',
      logo_uri: '',
      redirect_host: 'claude.ai',
      scopes: [
        { name: 'inbox:read', description: 'Read' },
        { name: 'inbox:send', description: 'Send' },
      ],
      workspaces: [{ id: 'w1', name: 'Acme', role: 'owner', send_enabled: false }],
    },
  })
  renderApp('/consent?client_id=c&redirect_uri=https://claude.ai/cb&scope=inbox:read+inbox:send')
  expect(await screen.findByText('Connect Claude?')).toBeInTheDocument()
  expect(screen.getByText('claude.ai')).toBeInTheDocument()
  expect(screen.queryByText('Send email replies on your behalf')).not.toBeInTheDocument()
  expect(screen.getByText(/Sending email isn't allowed/)).toBeInTheDocument()
})

test('magic link verification signs in and continues', async () => {
  let signedIn = false
  mockApi({
    'GET /api/me': () =>
      signedIn ? { user: MAYA, workspaces: [ACME] } : jsonError(401, 'Not signed in'),
    'POST /api/auth/magic-link/verify': () => {
      signedIn = true
      return { next: '/' }
    },
  })
  const { router } = renderApp('/auth/verify?token=abcdefghijkl')
  await waitFor(() => expect(router.state.location.pathname).toBe('/w/w1'))
})
