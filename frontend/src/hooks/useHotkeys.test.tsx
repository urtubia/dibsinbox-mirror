import { screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach } from 'vitest'

import { mockApi } from '@/test/api'
import { conversationApi, detail } from '@/test/fixtures'
import { renderApp } from '@/test/render'

afterEach(() => vi.unstubAllGlobals())

const row = (n: number) => ({
  ...detail,
  id: `c${n}`,
  number: n,
  subject: `Subject ${n}`,
  messages: undefined,
  activity: undefined,
})

function api(extra: Record<string, unknown> = {}) {
  return mockApi(
    conversationApi({
      'GET /api/w/w1/conversations': { items: [row(9), row(8), row(7)], next_cursor: null },
      'GET /api/w/w1/conversations/7': { ...detail, assignee: null, messages: [] },
      'GET /api/w/w1/conversations/8': { ...detail, id: 'c8', number: 8, subject: 'Subject 8', messages: [] },
      ...extra,
    }),
  )
}

const rowLink = (n: number) => document.querySelector(`a[data-conversation="${n}"]`)

test('j/k move through the list, o opens, / searches', async () => {
  api()
  renderApp('/w/w1')
  await screen.findByText('Subject 9')
  await userEvent.keyboard('j')
  expect(document.activeElement).toBe(rowLink(9))
  await userEvent.keyboard('jj')
  expect(document.activeElement).toBe(rowLink(7))
  await userEvent.keyboard('j') // stays on the last row
  expect(document.activeElement).toBe(rowLink(7))
  await userEvent.keyboard('k')
  expect(document.activeElement).toBe(rowLink(8))
  await userEvent.keyboard('o')
  expect(await screen.findByRole('heading', { name: 'Subject 8' })).toBeInTheDocument()

  await userEvent.keyboard('/')
  expect(document.activeElement).toBe(screen.getByLabelText('Search conversations'))
  // Typing in the search box doesn't trigger shortcuts.
  await userEvent.keyboard('jk')
  expect(screen.getByLabelText('Search conversations')).toHaveValue('jk')
})

test('a assigns, c closes, r focuses the reply editor and typing there is safe', async () => {
  const calls = api({
    'POST /api/w/w1/conversations/7/assign-to-me': { ...row(7), assignee: detail.assignee },
    'POST /api/w/w1/conversations/7/status': { ...row(7), status: 'closed' },
  })
  renderApp('/w/w1/c/7')
  await screen.findByRole('heading', { name: 'Order late' })
  const posted = (suffix: string) => calls.filter((r) => r.method === 'POST' && r.url.endsWith(suffix))

  await userEvent.keyboard('a')
  await waitFor(() => expect(posted('/assign-to-me')).toHaveLength(1))

  await userEvent.keyboard('r')
  const editor = screen.getByRole('region', { name: 'Composer' }).querySelector('[contenteditable="true"]')
  await waitFor(() => expect(document.activeElement).toBe(editor))
  await userEvent.keyboard('ca')
  expect(posted('/status')).toHaveLength(0)

  await userEvent.keyboard('{Escape}')
  expect(document.activeElement).not.toBe(editor)
  await userEvent.keyboard('c')
  await waitFor(() => expect(posted('/status')).toHaveLength(1))
  expect(await posted('/status')[0].clone().json()).toEqual({ status: 'closed' })
})

test('? shows the shortcuts help', async () => {
  api()
  renderApp('/w/w1')
  await screen.findByText('Subject 9')
  await userEvent.keyboard('?')
  expect(await screen.findByRole('dialog', { name: 'Keyboard shortcuts' })).toBeInTheDocument()
  expect(screen.getByText('Assign to me')).toBeInTheDocument()
})
