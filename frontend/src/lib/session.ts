import { QueryClient, queryOptions, useSuspenseQuery } from '@tanstack/react-query'

import { isApiError, me } from '@/api/client'

export const queryClient = new QueryClient({
  defaultOptions: {
    queries: {
      staleTime: 10_000,
      retry: (count, error) => !isApiError(error) && count < 2,
    },
  },
})

export const meQuery = queryOptions({
  queryKey: ['me'],
  queryFn: async () => (await me()).data,
  staleTime: 60_000,
})

export function useMe() {
  return useSuspenseQuery(meQuery).data
}

const LAST_WORKSPACE = 'lastWorkspace'

export function rememberWorkspace(id: string) {
  try {
    localStorage.setItem(LAST_WORKSPACE, id)
  } catch {
    /* private mode */
  }
}

export function lastWorkspace(): string | null {
  try {
    return localStorage.getItem(LAST_WORKSPACE)
  } catch {
    return null
  }
}

/** Only local paths are allowed as post-login destinations. */
export function safeNext(next: unknown): string {
  return typeof next === 'string' && next.startsWith('/') && !next.startsWith('//') ? next : '/'
}
