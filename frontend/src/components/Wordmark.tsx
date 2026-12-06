import { cn } from '@/lib/utils'

/** The app icon ("tonal stack"): one bar pulled from the pile. Source: docs/brand/icon.svg. */
export function AppIcon({ className }: { className?: string }) {
  return (
    <svg viewBox="0 0 512 512" aria-hidden className={cn('size-5 shrink-0', className)}>
      <rect width="512" height="512" rx="112" fill="#E85E00" />
      <rect x="108" y="142" width="240" height="60" rx="30" fill="#A94400" />
      <rect x="164" y="226" width="240" height="60" rx="30" fill="#FFFFFF" />
      <rect x="108" y="310" width="240" height="60" rx="30" fill="#A94400" />
    </svg>
  )
}

/** DibsInbox wordmark — camel case so it reads "Dibs · Inbox". */
export function Wordmark({ className }: { className?: string }) {
  return (
    <span className={cn('inline-flex items-center gap-2 font-semibold tracking-tight', className)}>
      <AppIcon className="size-[1.25em]" />
      <span>
        <span className="text-primary">Dibs</span>
        <span>Inbox</span>
      </span>
    </span>
  )
}
