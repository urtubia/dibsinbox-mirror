import { getRouteApi, Link, Outlet, useRouter } from '@tanstack/react-router'
import { Check, ChevronsUpDown, Keyboard, LogOut, Menu, Monitor, Moon, Plus, Settings, Sun } from 'lucide-react'
import { useEffect, useState } from 'react'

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
  DropdownMenuRadioGroup,
  DropdownMenuRadioItem,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from '@/components/ui/dropdown-menu'
import { Sheet, SheetContent, SheetTitle, SheetTrigger } from '@/components/ui/sheet'
import { useMe, useSignOut } from '@/lib/session'
import { type ThemeChoice, useTheme } from '@/lib/theme'

const route = getRouteApi('/_authed/w/$workspaceId')

export const navItemClass =
  'flex items-center gap-2 rounded-md px-2 py-2.5 text-sm md:py-1.5 text-sidebar-foreground/80 hover:bg-accent [&.active]:bg-accent [&.active]:font-medium aria-disabled:opacity-50'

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
        {me.can_create_workspace && (
          <>
            <DropdownMenuSeparator />
            <DropdownMenuItem asChild>
              <Link to="/welcome">
                <Plus /> New workspace
              </Link>
            </DropdownMenuItem>
          </>
        )}
      </DropdownMenuContent>
    </DropdownMenu>
  )
}

const THEMES: { value: ThemeChoice; label: string; icon: typeof Sun }[] = [
  { value: 'light', label: 'Light', icon: Sun },
  { value: 'dark', label: 'Dark', icon: Moon },
  { value: 'system', label: 'Auto', icon: Monitor },
]

function UserMenu({ onShowShortcuts }: { onShowShortcuts: () => void }) {
  const me = useMe()
  const signOut = useSignOut()
  const [theme, setTheme] = useTheme()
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
        <DropdownMenuSeparator />
        <DropdownMenuLabel className="text-xs font-normal text-muted-foreground">Theme</DropdownMenuLabel>
        <DropdownMenuRadioGroup value={theme} onValueChange={(v) => setTheme(v as ThemeChoice)}>
          {THEMES.map(({ value, label, icon: Icon }) => (
            <DropdownMenuRadioItem key={value} value={value} onSelect={(e) => e.preventDefault()}>
              <Icon /> {label}
            </DropdownMenuRadioItem>
          ))}
        </DropdownMenuRadioGroup>
        <DropdownMenuSeparator />
        <DropdownMenuItem onSelect={() => signOut.mutate()}>
          <LogOut /> Sign out
        </DropdownMenuItem>
      </DropdownMenuContent>
    </DropdownMenu>
  )
}

function SidebarContent({ onShowShortcuts }: { onShowShortcuts: () => void }) {
  const { workspaceId } = route.useParams()
  return (
    <>
      <Wordmark className="mb-3 px-2 text-lg" />
      <WorkspaceSwitcher />
      <div className="mt-3 min-h-0 flex-1 overflow-y-auto">
        <InboxNav workspaceId={workspaceId} />
      </div>
      <div className="flex flex-col gap-0.5 border-t pt-2">
        <Link className={navItemClass} to="/w/$workspaceId/settings/" params={{ workspaceId }}>
          <Settings className="size-4" /> Settings
        </Link>
        <UserMenu onShowShortcuts={onShowShortcuts} />
      </div>
    </>
  )
}

/** Phones and tablets: a top bar whose menu button opens the sidebar as a drawer. */
function MobileBar({ onShowShortcuts }: { onShowShortcuts: () => void }) {
  const [open, setOpen] = useState(false)
  const router = useRouter()
  // Close the drawer once a link in it (or anywhere) navigates.
  useEffect(() => router.subscribe('onBeforeNavigate', () => setOpen(false)), [router])
  return (
    <header className="flex shrink-0 items-center gap-2 border-b bg-sidebar px-2 pt-[env(safe-area-inset-top)] lg:hidden">
      <Sheet open={open} onOpenChange={setOpen}>
        <SheetTrigger
          aria-label="Open menu"
          className="flex size-11 items-center justify-center rounded-md hover:bg-accent"
        >
          <Menu className="size-5" />
        </SheetTrigger>
        <SheetContent>
          <SheetTitle className="sr-only">Menu</SheetTitle>
          <div className="flex min-h-0 flex-1 flex-col gap-1 p-3">
            <SidebarContent
              onShowShortcuts={() => {
                setOpen(false)
                onShowShortcuts()
              }}
            />
          </div>
        </SheetContent>
      </Sheet>
      <Wordmark className="text-base" />
    </header>
  )
}

/**
 * Three-pane layout: sidebar · conversation list · detail (rendered by child routes).
 * Below `lg` the sidebar becomes a drawer behind a top bar; below `md` the inbox shows the
 * list or the conversation, one at a time (see InboxLayout).
 */
export function AppShell() {
  const { workspaceId } = route.useParams()
  const [helpOpen, setHelpOpen] = useState(false)
  useHotkeys({ '?': () => setHelpOpen(true) })
  const showShortcuts = () => setHelpOpen(true)
  return (
    // Keyed so switching workspaces opens a fresh connection.
    <RealtimeProvider key={workspaceId} workspaceId={workspaceId}>
      <div className="flex h-dvh flex-col pb-[env(safe-area-inset-bottom)] lg:flex-row">
        <MobileBar onShowShortcuts={showShortcuts} />
        <aside className="hidden w-56 shrink-0 flex-col gap-1 border-r bg-sidebar p-3 lg:flex">
          <SidebarContent onShowShortcuts={showShortcuts} />
        </aside>
        <main className="flex min-h-0 min-w-0 flex-1">
          <Outlet />
        </main>
      </div>
      <ShortcutsHelp open={helpOpen} onOpenChange={setHelpOpen} />
    </RealtimeProvider>
  )
}
