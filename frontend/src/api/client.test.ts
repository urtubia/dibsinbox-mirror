import { afterEach, describe, expect, it, vi } from 'vitest'
import { ApiError, assignToMe, me } from './client'

function mockFetch(status: number, body: unknown) {
  const fn = vi.fn(
    async (_req: Request) =>
      new Response(JSON.stringify(body), {
        status,
        headers: { 'Content-Type': 'application/json' },
      }),
  )
  vi.stubGlobal('fetch', fn)
  return fn
}

afterEach(() => vi.unstubAllGlobals())

describe('api client', () => {
  it('sends the CSRF header with cookies and returns typed data', async () => {
    const fetch = mockFetch(200, { user: { id: 'u1', email: 'maya@example.com' }, workspaces: [] })
    const { data } = await me()
    expect(data.user.email).toBe('maya@example.com')
    const req = fetch.mock.calls[0][0]
    expect(req.headers.get('X-Requested-With')).toBe('fetch')
    expect(req.credentials).toBe('include')
    expect(new URL(req.url).pathname).toBe('/api/me')
  })

  it('throws ApiError with the server message and details', async () => {
    mockFetch(409, {
      error: 'conflict',
      message: 'Already assigned to Sam',
      reason: 'already_assigned',
      assignee_name: 'Sam',
    })
    const err = await assignToMe({
      path: { workspace_id: 'w', ref: '1' },
      body: { force: false },
    }).catch((e) => e)
    expect(err).toBeInstanceOf(ApiError)
    expect(err.status).toBe(409)
    expect(err.message).toBe('Already assigned to Sam')
    expect(err.details.reason).toBe('already_assigned')
  })
})
