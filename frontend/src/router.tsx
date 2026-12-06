import type { QueryClient } from '@tanstack/react-query'
import {
  createRootRouteWithContext,
  createRoute,
  createRouter,
  Outlet,
  redirect,
  type RouterHistory,
} from '@tanstack/react-router'
import { Toaster } from 'sonner'

import { isApiError } from '@/api/client'
import { AppShell } from '@/components/AppShell'
import { validateInboxSearch } from '@/lib/inbox'
import { lastWorkspace, meQuery, queryClient as defaultQueryClient, rememberWorkspace } from '@/lib/session'
import { ConsentPage } from '@/routes/consent'
import { ConversationPage } from '@/routes/conversation'
import { InboxLayout, NoConversationSelected } from '@/routes/inbox'
import { LoginPage } from '@/routes/login'
import { ConnectedAppsSettings } from '@/routes/settings/connected-apps'
import { GeneralSettings } from '@/routes/settings/general'
import { SettingsLayout } from '@/routes/settings/layout'
import { MailboxesSettings } from '@/routes/settings/mailboxes'
import { MembersSettings } from '@/routes/settings/members'
import { SavedRepliesSettings } from '@/routes/settings/saved-replies'
import { TagsSettings } from '@/routes/settings/tags'
import { VerifyPage } from '@/routes/verify'
import { WelcomePage } from '@/routes/welcome'

type RouterContext = { queryClient: QueryClient }

const rootRoute = createRootRouteWithContext<RouterContext>()({
  component: () => (
    <>
      <Outlet />
      <Toaster position="bottom-right" richColors />
    </>
  ),
})

const str = (v: unknown) => (typeof v === 'string' ? v : undefined)

const loginRoute = createRoute({
  getParentRoute: () => rootRoute,
  path: '/login',
  validateSearch: (s: Record<string, unknown>): { next?: string; error?: string } => ({
    next: str(s.next),
    error: str(s.error),
  }),
  component: LoginPage,
})

const verifyRoute = createRoute({
  getParentRoute: () => rootRoute,
  path: '/auth/verify',
  validateSearch: (s: Record<string, unknown>): { token?: string } => ({ token: str(s.token) }),
  component: VerifyPage,
})

/** Everything below requires a signed-in user. */
const authedRoute = createRoute({
  getParentRoute: () => rootRoute,
  id: '_authed',
  beforeLoad: async ({ context, location }) => {
    try {
      return { me: await context.queryClient.ensureQueryData(meQuery) }
    } catch (error) {
      if (isApiError(error, 401)) {
        throw redirect({ to: '/login', search: { next: location.href } })
      }
      throw error
    }
  },
  component: Outlet,
})

const homeRoute = createRoute({
  getParentRoute: () => authedRoute,
  path: '/',
  beforeLoad: ({ context }) => {
    const { workspaces } = context.me
    if (workspaces.length === 0) throw redirect({ to: '/welcome' })
    const last = lastWorkspace()
    const ws = workspaces.find((w) => w.id === last) ?? workspaces[0]
    throw redirect({ to: '/w/$workspaceId', params: { workspaceId: ws.id } })
  },
})

const welcomeRoute = createRoute({
  getParentRoute: () => authedRoute,
  path: '/welcome',
  // Nothing to set up for people who can't create a workspace once they belong to one.
  beforeLoad: ({ context }) => {
    const { workspaces, can_create_workspace } = context.me
    if (!can_create_workspace && workspaces.length > 0) throw redirect({ to: '/' })
  },
  component: WelcomePage,
})

const consentRoute = createRoute({
  getParentRoute: () => authedRoute,
  path: '/consent',
  component: ConsentPage,
})

const workspaceRoute = createRoute({
  getParentRoute: () => authedRoute,
  path: '/w/$workspaceId',
  beforeLoad: ({ context, params }) => {
    const ws = context.me.workspaces.find((w) => w.id === params.workspaceId)
    if (!ws) throw redirect({ to: '/' })
    rememberWorkspace(ws.id)
    return { workspace: ws }
  },
  component: AppShell,
})

/** Conversation list (middle pane); its search params pick the folder / filter / search. */
const inboxLayoutRoute = createRoute({
  getParentRoute: () => workspaceRoute,
  id: '_inbox',
  validateSearch: validateInboxSearch,
  component: InboxLayout,
})

const inboxRoute = createRoute({
  getParentRoute: () => inboxLayoutRoute,
  path: '/',
  component: NoConversationSelected,
})

const conversationRoute = createRoute({
  getParentRoute: () => inboxLayoutRoute,
  path: 'c/$number',
  component: ConversationPage,
})

const settingsRoute = createRoute({
  getParentRoute: () => workspaceRoute,
  path: 'settings',
  component: SettingsLayout,
})

const settingsChildren = (
  [
    ['/', GeneralSettings],
    ['mailboxes', MailboxesSettings],
    ['members', MembersSettings],
    ['saved-replies', SavedRepliesSettings],
    ['tags', TagsSettings],
  ] as const
).map(([path, component]) => createRoute({ getParentRoute: () => settingsRoute, path, component }))

const connectedAppsRoute = createRoute({
  getParentRoute: () => settingsRoute,
  path: 'connected-apps',
  component: ConnectedAppsSettings,
})

const routeTree = rootRoute.addChildren([
  loginRoute,
  verifyRoute,
  authedRoute.addChildren([
    homeRoute,
    welcomeRoute,
    consentRoute,
    workspaceRoute.addChildren([
      inboxLayoutRoute.addChildren([inboxRoute, conversationRoute]),
      settingsRoute.addChildren([...settingsChildren, connectedAppsRoute]),
    ]),
  ]),
])

export function makeRouter(
  queryClient: QueryClient = defaultQueryClient,
  history?: RouterHistory,
) {
  return createRouter({ routeTree, context: { queryClient }, defaultPreload: 'intent', history })
}

export const router = makeRouter()

declare module '@tanstack/react-router' {
  interface Register {
    router: typeof router
  }
}
