import { RouterProvider } from '@tanstack/react-router'
import { render, screen } from '@testing-library/react'

import { makeRouter } from '@/router'

test('renders the app shell with the DibsInbox wordmark', async () => {
  render(<RouterProvider router={makeRouter()} />)
  expect(await screen.findByText('Dibs')).toBeInTheDocument()
  expect(screen.getByText('Inbox', { selector: 'span' })).toBeInTheDocument()
  expect(screen.getByRole('button', { name: 'Assign to me' })).toBeDisabled()
})
