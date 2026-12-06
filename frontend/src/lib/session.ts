import {
  QueryClient,
  queryOptions,
  useMutation,
  useQueryClient,
  useSuspenseQuery,
} from '@tanstack/react-query'
import { useNavigate } from '@tanstack/react-router'

import { isApiError, logout, me } from '@/api/client'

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

export function useSignOut() {
  const queryClient = useQueryClient()
  const navigate = useNavigate()
  return useMutation({
    mutationFn: () => logout(),
    onSuccess: () => {
      queryClient.clear()
      navigate({ to: '/login' })
    },
  })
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
