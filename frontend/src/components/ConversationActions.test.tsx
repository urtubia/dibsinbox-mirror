import { screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach } from 'vitest'

import { snoozePresets } from '@/lib/actions'
import { jsonError, MAYA, mockApi } from '@/test/api'
import { conversationApi, detail } from '@/test/fixtures'
import { renderApp } from '@/test/render'

afterEach(() => vi.unstubAllGlobals())

const SAM = { id: 'u2', email: 'sam@acme.example', name: 'Sam', avatar_url: null }
const unassigned = { ...detail, assignee: null }
const summary = (extra: object) => {
  const { messages: _m, activity: _a, ...rest } = unassigned
  return { ...rest, ...extra }
}

function header() {
  return screen.getByRole('heading', { name: 'Order late' }).parentElement!.parentElement!
}

test('assign to me shows instantly, even before the server answers', async () => {
  let release!: () => void
  const gate = new Promise<void>((r) => (release = r))
  mockApi(
    conversationApi({
      'GET /api/w/w1/conversations/7': unassigned,
      'POST /api/w/w1/conversations/7/assign-to-me': async () => {
        await gate
        return summary({ assignee: MAYA })
      },
    }),
  )
  renderApp('/w/w1/c/7')
  await userEvent.click(await screen.findByRole('button', { name: 'Assign to me' }))
  // Optimistic: the header already says Maya while the request is still pending.
  expect(await within(header()).findByRole('button', { name: 'Assignee: Maya' })).toBeInTheDocument()
  release()
})

test('assign conflict rolls back and offers to take it over', async () => {
  mockApi(
    conversationApi({
      'GET /api/w/w1/conversations/7': { ...unassigned, assignee: SAM },
      'GET /api/w/w1/members': [
        { user: MAYA, role: 'owner', created_at: '2026-01-01T00:00:00Z' },
        { user: SAM, role: 'member', created_at: '2026-01-01T00:00:00Z' },
      ],
      'POST /api/w/w1/conversations/7/assign-to-me': () =>
        jsonError(409, 'Already assigned to Sam', { reason: 'already_assigned', assignee_name: 'Sam' }),
    }),
  )
  renderApp('/w/w1/c/7')
  await userEvent.click(await screen.findByRole('button', { name: 'Assign to me' }))
  expect(await screen.findByText('Already assigned to Sam')).toBeInTheDocument()
  expect(screen.getByRole('button', { name: 'Take it' })).toBeInTheDocument()
  await waitFor(() =>
    expect(within(header()).getByRole('button', { name: 'Assignee: Sam' })).toBeInTheDocument(),
  )
})

test('close and tag', async () => {
  let status = 'open'
  const calls = mockApi(
    conversationApi({
      'GET /api/w/w1/conversations/7': () => ({ ...unassigned, status }),
      'POST /api/w/w1/conversations/7/status': () => {
        status = 'closed'
        return summary({ status })
      },
      'POST /api/w/w1/conversations/7/tags': summary({ tags: [{ id: 't9', name: 'billing', color: 'gray' }] }),
    }),
  )
  renderApp('/w/w1/c/7')
  await userEvent.click(await screen.findByRole('button', { name: /Close/ }))
  expect(await within(header()).findByRole('button', { name: /Reopen/ })).toBeInTheDocument()
  const req = calls.find((r) => r.url.endsWith('/status'))!
  expect(await req.clone().json()).toEqual({ status: 'closed' })

  await userEvent.click(screen.getByRole('button', { name: 'Tags' }))
  await userEvent.type(await screen.findByLabelText('New tag'), 'billing{Enter}')
  await waitFor(() => expect(calls.some((r) => r.method === 'POST' && r.url.endsWith('/tags'))).toBe(true))
  const tagReq = calls.find((r) => r.method === 'POST' && r.url.endsWith('/tags'))!
  expect(await tagReq.clone().json()).toEqual({ names: ['billing'] })
})

test('snooze presets', () => {
  const friday = new Date('2026-12-04T15:00:00') // a Friday
  const [later, tomorrow, nextWeek] = snoozePresets(friday)
  expect(later.until.getHours()).toBe(18)
  expect(tomorrow.until.toDateString()).toBe(new Date(2026, 11, 5).toDateString())
  expect(tomorrow.until.getHours()).toBe(9)
  expect(nextWeek.until.getDay()).toBe(1)
  expect(nextWeek.until.getDate()).toBe(7)
})
