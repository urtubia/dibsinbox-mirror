import { screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach } from 'vitest'

import { MAYA, mockApi } from '@/test/api'
import { conversationApi } from '@/test/fixtures'
import { renderApp } from '@/test/render'

afterEach(() => vi.unstubAllGlobals())

const sentMessage = (state = 'sent') => ({
  id: 'd1', kind: 'reply', state, via: 'web', author_user_id: MAYA.id, contact_id: null,
  oauth_client_id: null, from: null, to: [], cc: [], subject: '', body_html: '', body_text: '',
  body_stripped: '', message_id_header: null, error: null, sent_at: null,
  created_at: '2026-12-05T10:00:00Z', updated_at: '2026-12-05T10:00:00Z', attachments: [],
})

async function typeInEditor(name: string, text: string) {
  const composer = await screen.findByRole('region', { name: 'Composer' })
  const editable = composer.querySelector('[contenteditable="true"]') as HTMLElement
  expect(editable).toBeTruthy()
  await userEvent.click(editable)
  await userEvent.keyboard(text)
  return { composer, name }
}

test('autosaves the reply draft, then sends it and closes the conversation', async () => {
  const calls = mockApi(
    conversationApi({
      'PUT /api/w/w1/conversations/7/draft': sentMessage('draft'),
      'POST /api/w/w1/messages/d1/send': sentMessage('sent'),
    }),
  )
  renderApp('/w/w1/c/7')
  const { composer } = await typeInEditor('Reply', 'Thanks for waiting!')
  expect(within(composer).getByText(/Casey <casey@example.com>/)).toBeInTheDocument()
  await waitFor(() => expect(within(composer).getByText('Draft saved')).toBeInTheDocument(), {
    timeout: 3000,
  })
  const save = calls.find((r) => r.method === 'PUT')!
  expect((await save.clone().json()).body_html).toContain('Thanks for waiting!')

  await userEvent.click(within(composer).getByRole('button', { name: 'More send options' }))
  await userEvent.click(await screen.findByRole('menuitem', { name: 'Send and close' }))
  await waitFor(() => expect(calls.some((r) => r.url.endsWith('/messages/d1/send'))).toBe(true))
  const sendReq = calls.find((r) => r.url.endsWith('/messages/d1/send'))!
  expect(await sendReq.clone().json()).toEqual({ status_after: 'closed' })
})

test('note mode adds an internal note', async () => {
  const calls = mockApi(
    conversationApi({ 'POST /api/w/w1/conversations/7/notes': { ...sentMessage(), kind: 'note' } }),
  )
  renderApp('/w/w1/c/7')
  await userEvent.click(await screen.findByRole('tab', { name: /Note/ }))
  const { composer } = await typeInEditor('Note', 'Looping in billing')
  await userEvent.click(within(composer).getByRole('button', { name: 'Add note' }))
  await waitFor(() => expect(calls.some((r) => r.url.endsWith('/notes'))).toBe(true))
  const req = calls.find((r) => r.url.endsWith('/notes'))!
  expect((await req.clone().json()).body_html).toContain('Looping in billing')
  expect(calls.some((r) => r.method === 'PUT')).toBe(false) // notes are never drafts
})

test('a connected app draft can be loaded into the composer', async () => {
  mockApi(conversationApi())
  renderApp('/w/w1/c/7')
  await userEvent.click(await screen.findByRole('button', { name: 'Edit and send this draft' }))
  const composer = screen.getByRole('region', { name: 'Composer' })
  await waitFor(() => expect(within(composer).getByText('It ships today.')).toBeInTheDocument())
})
