import { screen, within } from '@testing-library/react'
import { afterEach } from 'vitest'

import { mockApi } from '@/test/api'
import { conversationApi } from '@/test/fixtures'
import { renderApp } from '@/test/render'

afterEach(() => vi.unstubAllGlobals())

test('shows the thread: email in a sandboxed frame, notes, drafts and events', async () => {
  mockApi(conversationApi())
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
