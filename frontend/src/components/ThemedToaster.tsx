import { Toaster } from 'sonner'

import { useResolvedTheme } from '@/lib/theme'

/** Toasts in the app's current theme. */
export function ThemedToaster() {
  const theme = useResolvedTheme()
  return <Toaster position="bottom-right" richColors theme={theme} />
}
