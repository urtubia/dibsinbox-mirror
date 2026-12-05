import { Dialog, DialogContent, DialogDescription, DialogTitle } from '@/components/ui/dialog'
import { SHORTCUT_GROUPS } from '@/lib/shortcuts'

function Kbd({ children }: { children: string }) {
  return (
    <kbd className="min-w-6 rounded border bg-muted px-1.5 py-0.5 text-center font-mono text-xs">
      {children}
    </kbd>
  )
}

export function ShortcutsHelp({ open, onOpenChange }: { open: boolean; onOpenChange: (v: boolean) => void }) {
  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent>
        <DialogTitle className="text-base font-semibold">Keyboard shortcuts</DialogTitle>
        <DialogDescription className="mt-1 text-sm text-muted-foreground">
          Shortcuts work when you're not typing in a field.
        </DialogDescription>
        <div className="mt-4 grid gap-5 sm:grid-cols-2">
          {SHORTCUT_GROUPS.map((g) => (
            <section key={g.title}>
              <h3 className="mb-2 text-xs font-medium tracking-wide text-muted-foreground uppercase">
                {g.title}
              </h3>
              <dl className="flex flex-col gap-1.5">
                {g.items.map((s) => (
                  <div key={s.label} className="flex items-center justify-between gap-3 text-sm">
                    <dt>{s.label}</dt>
                    <dd className="flex gap-1">
                      {s.keys.map((k) => (
                        <Kbd key={k}>{k}</Kbd>
                      ))}
                    </dd>
                  </div>
                ))}
              </dl>
            </section>
          ))}
        </div>
      </DialogContent>
    </Dialog>
  )
}
