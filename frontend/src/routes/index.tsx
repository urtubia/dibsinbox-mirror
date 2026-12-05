import { Button } from '@/components/ui/button'

export function InboxPage() {
  return (
    <div className="flex flex-1">
      <section className="w-96 shrink-0 border-r p-4">
        <h1 className="text-sm font-medium text-muted-foreground">Conversations</h1>
        <p className="mt-6 text-sm text-muted-foreground">Nothing here yet. Every email gets claimed.</p>
      </section>
      <section className="flex flex-1 items-center justify-center">
        <div className="text-center">
          <p className="text-lg font-medium">Call it. Close it.</p>
          <Button className="mt-4" disabled>
            Call dibs
          </Button>
        </div>
      </section>
    </div>
  )
}
