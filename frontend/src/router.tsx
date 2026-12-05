import { createRootRoute, createRoute, createRouter } from '@tanstack/react-router'

import { AppShell } from '@/components/AppShell'
import { InboxPage } from '@/routes/index'

const rootRoute = createRootRoute({ component: AppShell })

const indexRoute = createRoute({
  getParentRoute: () => rootRoute,
  path: '/',
  component: InboxPage,
})

const routeTree = rootRoute.addChildren([indexRoute])

export function makeRouter() {
  return createRouter({ routeTree })
}

export const router = makeRouter()

declare module '@tanstack/react-router' {
  interface Register {
    router: typeof router
  }
}
