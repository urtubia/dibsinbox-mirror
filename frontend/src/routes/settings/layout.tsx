import { getRouteApi, Link, Outlet } from '@tanstack/react-router'
import { Bot, Inbox, MessageSquareText, Settings2, Tag, Users } from 'lucide-react'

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
  return (
    <div className="flex min-w-0 flex-1">
      <nav aria-label="Settings" className="flex w-60 shrink-0 flex-col gap-0.5 border-r p-3">
        <h2 className="mb-2 px-2 text-xs font-medium tracking-wide text-muted-foreground uppercase">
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
