import { Link, Outlet } from '@tanstack/react-router'
import { Inbox, Settings, UserCheck, Users } from 'lucide-react'
import type { ReactNode } from 'react'

import { Wordmark } from '@/components/Wordmark'

function NavItem({ to, icon, children }: { to: string; icon: ReactNode; children: ReactNode }) {
  return (
    <Link
      to={to}
      className="flex items-center gap-2 rounded-md px-2 py-1.5 text-sm text-sidebar-foreground/80 hover:bg-accent [&.active]:bg-accent [&.active]:font-medium"
    >
      {icon}
      {children}
    </Link>
  )
}

/** Three-pane layout: sidebar · conversation list · detail (rendered by child routes). */
export function AppShell() {
  return (
    <div className="flex h-screen">
      <aside className="flex w-56 shrink-0 flex-col gap-1 border-r bg-sidebar p-3">
        <Wordmark className="mb-4 px-2 text-lg" />
        <NavItem to="/" icon={<Inbox className="size-4" />}>
          Inbox
        </NavItem>
        <NavItem to="/" icon={<UserCheck className="size-4" />}>
          Mine
        </NavItem>
        <NavItem to="/" icon={<Users className="size-4" />}>
          Unassigned
        </NavItem>
        <div className="mt-auto">
          <NavItem to="/" icon={<Settings className="size-4" />}>
            Settings
          </NavItem>
        </div>
      </aside>
      <main className="flex min-w-0 flex-1">
        <Outlet />
      </main>
    </div>
  )
}
