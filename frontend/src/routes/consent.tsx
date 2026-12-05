import { useMutation, useQuery } from '@tanstack/react-query'
import { useRouterState } from '@tanstack/react-router'
import { ShieldCheck } from 'lucide-react'
import { useState } from 'react'

import { consentDecision, consentInfo } from '@/api/client'
import { Button } from '@/components/ui/button'
import { CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { Label } from '@/components/ui/label'
import { useMe } from '@/lib/session'
import { AuthLayout } from '@/routes/login'

const AUTH_PARAMS = [
  'client_id',
  'redirect_uri',
  'response_type',
  'scope',
  'state',
  'code_challenge',
  'code_challenge_method',
  'resource',
] as const

function useAuthorizeParams() {
  const search = useRouterState({ select: (s) => s.location.searchStr })
  const raw = new URLSearchParams(search)
  return Object.fromEntries(AUTH_PARAMS.map((k) => [k, raw.get(k) ?? ''])) as Record<
    (typeof AUTH_PARAMS)[number],
    string
  >
}

const SCOPE_LABELS: Record<string, string> = {
  'inbox:read': 'Read conversations, messages, contacts and tags',
  'inbox:write': 'Assign, change status, tag, add notes and write drafts',
  'inbox:send': 'Send email replies on your behalf',
  offline_access: 'Stay connected without signing in again',
}

/** OAuth consent: an app (e.g. Claude) asks to act on your behalf in one workspace. */
export function ConsentPage() {
  const params = useAuthorizeParams()
  const me = useMe()
  const info = useQuery({
    queryKey: ['consent', params],
    queryFn: async () => (await consentInfo({ query: params })).data,
    retry: false,
  })
  const [workspaceId, setWorkspaceId] = useState<string | null>(null)
  const chosen = workspaceId ?? info.data?.workspaces[0]?.id ?? null
  const decide = useMutation({
    mutationFn: async (approve: boolean) =>
      (
        await consentDecision({
          query: params,
          body: { approve, workspace_id: approve ? chosen : null },
        })
      ).data,
    onSuccess: (data) => window.location.assign(data.redirect_url),
  })

  if (info.isPending) {
    return (
      <AuthLayout>
        <CardHeader className="pb-6">
          <CardTitle>Loading…</CardTitle>
        </CardHeader>
      </AuthLayout>
    )
  }
  if (info.isError) {
    return (
      <AuthLayout>
        <CardHeader className="pb-6">
          <CardTitle>This connection request is invalid</CardTitle>
          <CardDescription>{info.error.message}</CardDescription>
        </CardHeader>
      </AuthLayout>
    )
  }

  const { client_name, redirect_host, scopes, workspaces } = info.data
  const ws = workspaces.find((w) => w.id === chosen)
  const wantsSend = scopes.some((s) => s.name === 'inbox:send')

  return (
    <AuthLayout>
      <CardHeader>
        <ShieldCheck className="mb-2 size-6 text-primary" />
        <CardTitle>Connect {client_name}?</CardTitle>
        <CardDescription>
          <strong className="text-foreground">{client_name}</strong> wants to use your team inbox
          as <strong className="text-foreground">{me.user.name || me.user.email}</strong>. You'll
          return to <strong className="text-foreground">{redirect_host}</strong>.
        </CardDescription>
      </CardHeader>
      <CardContent className="flex flex-col gap-4">
        {workspaces.length === 0 ? (
          <p className="text-sm text-muted-foreground">
            You're not in any workspace yet. Create one first, then connect again.
          </p>
        ) : (
          <div className="flex flex-col gap-2">
            <Label htmlFor="workspace">Workspace</Label>
            <select
              id="workspace"
              className="h-9 rounded-md border bg-transparent px-2 text-sm"
              value={chosen ?? ''}
              onChange={(e) => setWorkspaceId(e.target.value)}
            >
              {workspaces.map((w) => (
                <option key={w.id} value={w.id}>
                  {w.name}
                </option>
              ))}
            </select>
          </div>
        )}
        <div>
          <p className="mb-2 text-sm font-medium">It will be able to:</p>
          <ul className="flex flex-col gap-1.5 text-sm text-muted-foreground">
            {scopes
              .filter((s) => s.name !== 'inbox:send' || ws?.send_enabled)
              .map((s) => (
                <li key={s.name} className="flex gap-2">
                  <span aria-hidden className="text-primary">
                    ✓
                  </span>
                  {SCOPE_LABELS[s.name] ?? s.description}
                </li>
              ))}
          </ul>
          {wantsSend && ws && !ws.send_enabled && (
            <p className="mt-3 text-xs text-muted-foreground">
              Sending email isn't allowed for connected apps in {ws.name}; it can write drafts for
              your team to review instead.
            </p>
          )}
        </div>
        {decide.isError && (
          <p role="alert" className="text-sm text-destructive">
            {decide.error.message}
          </p>
        )}
        <div className="flex gap-2">
          <Button
            className="flex-1"
            disabled={!chosen || decide.isPending}
            onClick={() => decide.mutate(true)}
          >
            Allow
          </Button>
          <Button
            variant="outline"
            className="flex-1"
            disabled={decide.isPending}
            onClick={() => decide.mutate(false)}
          >
            Cancel
          </Button>
        </div>
      </CardContent>
    </AuthLayout>
  )
}
