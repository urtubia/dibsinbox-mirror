import { useQuery } from '@tanstack/react-query'
import { getRouteApi } from '@tanstack/react-router'

import { revokeGrant, updateWorkspace } from '@/api/client'
import { ConfirmButton, CopyField, ReadOnlyNote, Section, SettingsPage, Switch } from '@/components/settings/kit'
import { formatDateTime } from '@/lib/conversation'
import {
  authConfigQuery,
  grantsQuery,
  SCOPE_LABELS,
  useSettingsMutation,
  useWorkspaceRole,
} from '@/lib/settings'

const route = getRouteApi('/_authed/w/$workspaceId/settings/connected-apps')

function Step({ n, children }: { n: number; children: React.ReactNode }) {
  return (
    <li className="flex gap-3 text-sm">
      <span className="flex size-5 shrink-0 items-center justify-center rounded-full bg-muted text-xs font-medium">
        {n}
      </span>
      <span>{children}</span>
    </li>
  )
}

export function ConnectedAppsSettings() {
  const { workspaceId } = route.useParams()
  const { me, isAdmin } = useWorkspaceRole(workspaceId)
  const ws = me.workspaces.find((w) => w.id === workspaceId)!
  const config = useQuery(authConfigQuery)
  const grants = useQuery(grantsQuery)
  const mine = grants.data?.filter((g) => g.workspace_id === workspaceId) ?? []
  const mcpUrl = config.data?.mcp_url ?? ''

  const setSend = useSettingsMutation(
    workspaceId,
    (enabled: boolean) =>
      updateWorkspace({ path: { workspace_id: workspaceId }, body: { mcp_send_enabled: enabled } }),
    {
      success: (_r, enabled) =>
        enabled ? 'Connected apps can now send replies' : 'Connected apps can only draft replies',
    },
  )
  const disconnect = useSettingsMutation(
    workspaceId,
    (v: { id: string; name: string }) => revokeGrant({ path: { grant_id: v.id } }),
    { success: (_r, v) => `Disconnected ${v.name}` },
  )

  return (
    <SettingsPage
      title="Claude & connected apps"
      description="Let Claude (or another AI assistant that supports MCP) read and work on conversations with you."
    >
      <Section title="Connect Claude" description="Each person connects their own Claude account.">
        <div className="flex flex-col gap-4">
          <div className="flex flex-col gap-1.5">
            <p className="text-sm font-medium">Connector URL</p>
            {mcpUrl ? <CopyField label="Connector URL" value={mcpUrl} /> : null}
          </div>
          <div>
            <p className="mb-2 text-sm font-medium">Claude (web, desktop and mobile)</p>
            <ol className="flex flex-col gap-1.5">
              <Step n={1}>
                Open <span className="font-medium">Settings → Connectors → Add custom connector</span>.
              </Step>
              <Step n={2}>Give it a name (for example “Team inbox”) and paste the connector URL.</Step>
              <Step n={3}>
                Click <span className="font-medium">Connect</span>, sign in here, choose{' '}
                <span className="font-medium">{ws.name}</span> and approve.
              </Step>
            </ol>
          </div>
          <div>
            <p className="mb-2 text-sm font-medium">Claude Code</p>
            <CopyField label="Claude Code command" value={`claude mcp add --transport http inbox ${mcpUrl}`} />
            <p className="mt-1.5 text-xs text-muted-foreground">
              Then run <code>/mcp</code> in Claude Code and choose <span className="font-medium">inbox → Authenticate</span>.
            </p>
          </div>
          <p className="text-xs text-muted-foreground">
            Try asking: “What's unassigned in Support? Take the oldest one and draft a reply.”
          </p>
        </div>
      </Section>

      <Section
        title="Sending replies"
        description="By default, connected apps only write drafts that a teammate reviews and sends."
      >
        <div className="flex items-start gap-3">
          <Switch
            label="Allow connected apps to send replies"
            checked={ws.mcp_send_enabled}
            disabled={!isAdmin || setSend.isPending}
            onCheckedChange={(v) => setSend.mutate(v)}
          />
          <div className="text-sm">
            <p className="font-medium">Allow connected apps to send replies</p>
            <p className="text-xs text-muted-foreground">
              When on, people can approve the “send” permission when they connect (reconnect
              existing connections to get it). Turning it off takes effect immediately.
            </p>
          </div>
        </div>
        {!isAdmin && (
          <div className="mt-3">
            <ReadOnlyNote>Only admins and owners can change this.</ReadOnlyNote>
          </div>
        )}
      </Section>

      <Section
        title="Your connections"
        description="Apps you've connected to this workspace. Everything they do is shown as you, “via” the app."
      >
        {grants.isPending ? (
          <p className="text-sm text-muted-foreground">Loading…</p>
        ) : mine.length === 0 ? (
          <p className="text-sm text-muted-foreground">You haven't connected any apps yet.</p>
        ) : (
          <ul className="-my-2 divide-y">
            {mine.map((g) => (
              <li key={g.id} className="flex items-start gap-3 py-3">
                <div className="min-w-0 flex-1">
                  <p className="text-sm font-medium">{g.client_name}</p>
                  <ul className="mt-1 list-disc pl-4 text-xs text-muted-foreground">
                    {g.scopes
                      .filter((s) => s in SCOPE_LABELS && s !== 'offline_access')
                      .map((s) => (
                        <li key={s}>{SCOPE_LABELS[s]}</li>
                      ))}
                  </ul>
                  <p className="mt-1 text-xs text-muted-foreground">
                    Connected {formatDateTime(g.created_at)}
                    {g.last_used_at ? ` · last used ${formatDateTime(g.last_used_at)}` : ' · never used'}
                  </p>
                </div>
                <ConfirmButton
                  variant="outline"
                  size="sm"
                  title={`Disconnect ${g.client_name}?`}
                  description="It loses access right away. You can connect it again later."
                  confirmLabel="Disconnect"
                  onConfirm={() => disconnect.mutate({ id: g.id, name: g.client_name })}
                >
                  Disconnect
                </ConfirmButton>
              </li>
            ))}
          </ul>
        )}
      </Section>
    </SettingsPage>
  )
}
