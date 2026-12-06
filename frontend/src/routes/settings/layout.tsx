import { getRouteApi, Link, Outlet, useLocation } from '@tanstack/react-router'
import { Bot, Inbox, MessageSquareText, Settings2, Tag, Users } from 'lucide-react'
import { useEffect, useRef } from 'react'

import { navItemClass } from '@/components/AppShell'

const route = getRouteApi('/_authed/w/$workspaceId/settings')

const ITEMS = [
  { to: '/w/$workspaceId/settings/', label: 'General', icon: Settings2, exact: true },
  { to: '/w/$workspaceId/settings/mailboxes', label: 'Mailboxes', icon: Inbox },
  { to: '/w/$workspaceId/settings/members', label: 'Members', icon: Users },
  { to: '/w/$workspaceId/settings/saved-replies', label: 'Saved replies', icon: MessageSquareText },
  { to: '/w/$workspaceId/settings/tags', label: 'Tags', icon: Tag },
  { to: '/w/$workspaceId/settings/connected-apps', label: 'Claude & connected apps', icon: Bot },
] as const

export function SettingsLayout() {
  const { workspaceId } = route.useParams()
  const nav = useRef<HTMLElement>(null)
  const pathname = useLocation({ select: (l) => l.pathname })
  // On small screens the tabs scroll sideways: keep the current one in view.
  useEffect(() => {
    nav.current?.querySelector('a.active')?.scrollIntoView?.({ block: 'nearest', inline: 'nearest' })
  }, [pathname])
  return (
    <div className="flex min-w-0 flex-1 flex-col md:flex-row">
      {/* A scrolling row of tabs on small screens, a column from md up. */}
      <nav
        ref={nav}
        aria-label="Settings"
        className="flex shrink-0 gap-0.5 overflow-x-auto border-b p-2 whitespace-nowrap md:w-60 md:flex-col md:overflow-x-visible md:border-r md:border-b-0 md:p-3"
      >
        <h2 className="mb-2 hidden px-2 text-xs font-medium tracking-wide text-muted-foreground uppercase md:block">
          Settings
        </h2>
        {ITEMS.map(({ to, label, icon: Icon, ...rest }) => (
          <Link
            key={to}
            to={to}
            params={{ workspaceId }}
            activeOptions={{ exact: 'exact' in rest }}
            className={navItemClass}
          >
            <Icon className="size-4" /> {label}
          </Link>
        ))}
      </nav>
      <div className="min-w-0 flex-1 overflow-y-auto">
        <Outlet />
      </div>
    </div>
  )
}
