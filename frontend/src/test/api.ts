import { vi } from 'vitest'

type Handler = (req: Request, url: URL) => unknown | Response | Promise<unknown | Response>

/** Stub fetch with handlers keyed by "METHOD /path" (path may end in * for a prefix). */
export function mockApi(routes: Record<string, Handler | unknown>) {
  const calls: Request[] = []
  const fn = vi.fn(async (req: Request) => {
    calls.push(req)
    const url = new URL(req.url)
    const key = `${req.method} ${url.pathname}`
    const match =
      routes[key] ??
      Object.entries(routes).find(([k]) => k.endsWith('*') && key.startsWith(k.slice(0, -1)))?.[1]
    if (match === undefined) {
      return new Response(JSON.stringify({ error: 'not_found', message: `No mock for ${key}` }), {
        status: 404,
        headers: { 'Content-Type': 'application/json' },
      })
    }
    const out = typeof match === 'function' ? await (match as Handler)(req, url) : match
    if (out instanceof Response) return out
    return new Response(out === null ? null : JSON.stringify(out), {
      status: out === null ? 204 : 200,
      headers: { 'Content-Type': 'application/json' },
    })
  })
  vi.stubGlobal('fetch', fn)
  return calls
}

export function jsonError(status: number, message: string, extra: object = {}) {
  return new Response(JSON.stringify({ error: 'error', message, ...extra }), {
    status,
    headers: { 'Content-Type': 'application/json' },
  })
}

export const MAYA = { id: 'u1', email: 'maya@acme.example', name: 'Maya', avatar_url: null }
export const ACME = { id: 'w1', name: 'Acme', slug: 'acme', mcp_send_enabled: false, role: 'owner' }
