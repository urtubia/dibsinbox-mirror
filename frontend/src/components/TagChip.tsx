import { TAG_COLOR_CLASSES as COLORS } from '@/lib/tags'
import { cn } from '@/lib/utils'


export function TagChip({
  name,
  color,
  className,
}: {
  name: string
  color?: string
  className?: string
}) {
  return (
    <span
      className={cn(
        'inline-flex items-center rounded px-1.5 py-0.5 text-[11px] font-medium',
        COLORS[color ?? 'gray'] ?? COLORS.gray,
        className,
      )}
    >
      {name}
    </span>
  )
}
