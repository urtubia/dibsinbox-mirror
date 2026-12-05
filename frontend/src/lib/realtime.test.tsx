import { act, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach } from 'vitest'

import { describePresence } from '@/lib/realtime'
import { mockApi } from '@/test/api'
import { conversationApi, detail } from '@/test/fixtures'
import { renderApp } from '@/test/render'
import { FakeSocket } from '@/test/socket'

afterEach(() => vi.unstubAllGlobals())

const SAM = { user_id: 'u2', name: 'Sam' }

async function openConversation() {
  const calls = mockApi(conversationApi({ 'GET /api/w/w1/conversations/7': { ...detail, messages: [] } }))
  renderApp('/w/w1/c/7')
  await screen.findByRole('heading', { name: 'Order late' })
  await waitFor(() => expect(FakeSocket.latest().readyState).toBe(FakeSocket.OPEN))
  return { calls, socket: FakeSocket.latest() }
}

test('connects to the workspace socket and reports viewing, then replying', async () => {
  const { socket } = await openConversation()
  expect(socket.url).toBe(`ws://${window.location.host}/api/w/w1/realtime`)
  await waitFor(() =>
    expect(socket.sent).toContainEqual({ type: 'presence', conversation_id: 'c1', state: 'viewing' }),
  )
  const composer = screen.getByRole('region', { name: 'Composer' })
  await userEvent.click(composer.querySelector('[contenteditable="true"]')!)
  await userEvent.keyboard('On it')
  await waitFor(() =>
    expect(socket.sent).toContainEqual({ type: 'presence', conversation_id: 'c1', state: 'replying' }),
  )
})

test('events from teammates refetch what is on screen', async () => {
  const { calls, socket } = await openConversation()
  const detailFetches = () =>
    calls.filter((r) => r.method === 'GET' && new URL(r.url).pathname === '/api/w/w1/conversations/7').length
  const before = detailFetches()
  act(() => {
    // A burst of events costs one refetch.
    socket.receive({ type: 'conversation.updated', conversation_id: 'c1' })
    socket.receive({ type: 'message.created', conversation_id: 'c1', message_id: 'm9' })
  })
  await waitFor(() => expect(detailFetches()).toBe(before + 1))
})

test('shows who else is here and warns when someone else is replying', async () => {
  const { socket } = await openConversation()
  act(() =>
    socket.receive({
      type: 'presence',
      conversation_id: 'c1',
      users: [{ ...SAM, state: 'viewing' }, { user_id: 'u1', name: 'Maya', state: 'viewing' }],
      collision: false,
    }),
  )
  // Myself (Maya) is left out.
  expect(await screen.findByText('Sam is viewing')).toBeInTheDocument()
  expect(screen.queryByText(/also replying/)).not.toBeInTheDocument()

  act(() =>
    socket.receive({
      type: 'presence',
      conversation_id: 'c1',
      users: [{ ...SAM, state: 'replying' }],
      collision: false,
    }),
  )
  expect(await screen.findByText('Sam is replying')).toBeInTheDocument()
  expect(screen.getByRole('alert')).toHaveTextContent('Sam is also replying')
})

test('describePresence', () => {
  expect(
    describePresence([
      { user_id: '1', name: 'Ana', state: 'replying' },
      { user_id: '2', name: 'Bo', state: 'viewing' },
      { user_id: '3', name: 'Cy', state: 'viewing' },
    ]),
  ).toBe('Ana is replying · Bo and Cy are viewing')
})
