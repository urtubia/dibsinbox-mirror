/**
 * Typed API client, generated from the backend's OpenAPI schema (`npm run gen:api`).
 *
 * Same-origin requests with the session cookie. Every request carries `X-Requested-With`,
 * which the API requires on cookie-authenticated writes (CSRF defense).
 */
import { client } from './gen/client.gen'

export * from './gen'
export type * from './gen/types.gen'

/** An error response from the API: `{ error, message, ...details }`. */
export class ApiError extends Error {
  readonly status: number
  readonly code: string
  readonly details: Record<string, unknown>

  constructor(status: number, body: unknown) {
    const data = (body && typeof body === 'object' ? body : {}) as Record<string, unknown>
    const message =
      typeof data.message === 'string'
        ? data.message
        : typeof data.detail === 'string'
          ? data.detail
          : `Request failed (${status})`
    super(message)
    this.name = 'ApiError'
    this.status = status
    this.code = typeof data.error === 'string' ? data.error : status === 422 ? 'invalid' : 'error'
    const { error: _e, message: _m, ...details } = data
    this.details = details
  }
}

export function isApiError(e: unknown, status?: number): e is ApiError {
  return e instanceof ApiError && (status === undefined || e.status === status)
}

client.setConfig({
  // Same origin; absolute so it also works where relative URLs can't be parsed (tests).
  baseUrl: typeof window === 'undefined' ? '' : window.location.origin,
  credentials: 'include',
  headers: { 'X-Requested-With': 'fetch' },
  throwOnError: true,
})

client.interceptors.error.use((error, response) => {
  if (error instanceof ApiError) return error
  if (!response) return error instanceof Error ? error : new Error(String(error))
  return new ApiError(response.status, error)
})

export { client }
