import { useQueryClient } from '@tanstack/react-query'
import { type ReactNode, useEffect, useState } from 'react'

import { RealtimeContext } from '@/hooks/useRealtime'
import { RealtimeClient } from '@/lib/realtime'

/** One live connection per open workspace. */
export function RealtimeProvider({ workspaceId, children }: { workspaceId: string; children: ReactNode }) {
  const queryClient = useQueryClient()
  const [client] = useState(() => new RealtimeClient(workspaceId, queryClient))
  useEffect(() => {
    client.start()
    return () => client.stop()
  }, [client])
  return <RealtimeContext.Provider value={client}>{children}</RealtimeContext.Provider>
}
