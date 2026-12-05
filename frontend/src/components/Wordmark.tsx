import { cn } from '@/lib/utils'

/** DibsInbox wordmark — camel case so it reads "Dibs · Inbox". */
export function Wordmark({ className }: { className?: string }) {
  return (
    <span className={cn('font-semibold tracking-tight', className)}>
      <span aria-hidden>✋ </span>
      <span className="text-primary">Dibs</span>
      <span>Inbox</span>
    </span>
  )
}
