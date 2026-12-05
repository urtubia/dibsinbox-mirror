import { useMutation, useQueryClient } from '@tanstack/react-query'
import { getRouteApi, Link, Outlet, useNavigate } from '@tanstack/react-router'
import { Check, ChevronsUpDown, Keyboard, LogOut, Plus, Settings } from 'lucide-react'
import { useState } from 'react'

import { logout } from '@/api/client'
import { RealtimeProvider } from '@/components/RealtimeProvider'
import { ShortcutsHelp } from '@/components/ShortcutsHelp'
import { InboxNav } from '@/components/Sidebar'
import { useHotkeys } from '@/hooks/useHotkeys'
import { UserAvatar } from '@/components/UserAvatar'
import { Wordmark } from '@/components/Wordmark'
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuLabel,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from '@/components/ui/dropdown-menu'
import { useMe } from '@/lib/session'

const route = getRouteApi('/_authed/w/$workspaceId')

export const navItemClass =
  'flex items-center gap-2 rounded-md px-2 py-1.5 text-sm text-sidebar-foreground/80 hover:bg-accent [&.active]:bg-accent [&.active]:font-medium aria-disabled:opacity-50'

function WorkspaceSwitcher() {
  const me = useMe()
  const { workspaceId } = route.useParams()
  const current = me.workspaces.find((w) => w.id === workspaceId)
  return (
    <DropdownMenu>
      <DropdownMenuTrigger className="flex w-full items-center gap-2 rounded-md px-2 py-1.5 text-left text-sm font-medium hover:bg-accent">
        <span className="flex size-6 items-center justify-center rounded bg-primary text-xs text-primary-foreground">
          {current?.name[0]?.toUpperCase()}
        </span>
        <span className="flex-1 truncate">{current?.name}</span>
        <ChevronsUpDown className="size-4 text-muted-foreground" />
      </DropdownMenuTrigger>
      <DropdownMenuContent align="start" className="w-56">
        <DropdownMenuLabel>Workspaces</DropdownMenuLabel>
        {me.workspaces.map((w) => (
          <DropdownMenuItem key={w.id} asChild>
            <Link to="/w/$workspaceId" params={{ workspaceId: w.id }}>
              <span className="flex-1 truncate">{w.name}</span>
              {w.id === workspaceId && <Check />}
            </Link>
          </DropdownMenuItem>
        ))}
        <DropdownMenuSeparator />
        <DropdownMenuItem asChild>
          <Link to="/welcome">
            <Plus /> New workspace
          </Link>
        </DropdownMenuItem>
      </DropdownMenuContent>
    </DropdownMenu>
  )
}

function UserMenu({ onShowShortcuts }: { onShowShortcuts: () => void }) {
  const me = useMe()
  const queryClient = useQueryClient()
  const navigate = useNavigate()
  const signOut = useMutation({
    mutationFn: () => logout(),
    onSuccess: () => {
      queryClient.clear()
      navigate({ to: '/login' })
    },
  })
  return (
    <DropdownMenu>
      <DropdownMenuTrigger className="flex w-full items-center gap-2 rounded-md px-2 py-1.5 text-left text-sm hover:bg-accent">
        <UserAvatar name={me.user.name || me.user.email} url={me.user.avatar_url} />
        <span className="flex-1 truncate">{me.user.name || me.user.email}</span>
      </DropdownMenuTrigger>
      <DropdownMenuContent align="start" side="top" className="w-56">
        <DropdownMenuLabel className="truncate">{me.user.email}</DropdownMenuLabel>
        <DropdownMenuItem onSelect={onShowShortcuts}>
          <Keyboard /> Keyboard shortcuts
          <kbd className="ml-auto text-xs text-muted-foreground">?</kbd>
        </DropdownMenuItem>
        <DropdownMenuItem onSelect={() => signOut.mutate()}>
          <LogOut /> Sign out
        </DropdownMenuItem>
      </DropdownMenuContent>
    </DropdownMenu>
  )
}

/** Three-pane layout: sidebar · conversation list · detail (rendered by child routes). */
export function AppShell() {
  const { workspaceId } = route.useParams()
  const params = { workspaceId }
  const [helpOpen, setHelpOpen] = useState(false)
  useHotkeys({ '?': () => setHelpOpen(true) })
  return (
    // Keyed so switching workspaces opens a fresh connection.
    <RealtimeProvider key={workspaceId} workspaceId={workspaceId}>
      <div className="flex h-screen">
        <aside className="flex w-56 shrink-0 flex-col gap-1 border-r bg-sidebar p-3">
          <Wordmark className="mb-3 px-2 text-lg" />
          <WorkspaceSwitcher />
          <div className="mt-3 min-h-0 flex-1">
            <InboxNav workspaceId={workspaceId} />
          </div>
          <div className="flex flex-col gap-0.5 border-t pt-2">
            <Link className={navItemClass} to="/w/$workspaceId/settings/" params={params}>
              <Settings className="size-4" /> Settings
            </Link>
            <UserMenu onShowShortcuts={() => setHelpOpen(true)} />
          </div>
        </aside>
        <main className="flex min-w-0 flex-1">
          <Outlet />
        </main>
      </div>
      <ShortcutsHelp open={helpOpen} onOpenChange={setHelpOpen} />
    </RealtimeProvider>
  )
}
