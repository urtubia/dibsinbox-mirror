import { getRouteApi, useNavigate } from '@tanstack/react-router'
import { useState } from 'react'

import { removeMember, updateWorkspace } from '@/api/client'
import { ConfirmButton, ReadOnlyNote, Section, SettingsPage } from '@/components/settings/kit'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { ROLE_HELP, ROLE_LABELS, useSettingsMutation, useWorkspaceRole } from '@/lib/settings'

const route = getRouteApi('/_authed/w/$workspaceId/settings/')

export function GeneralSettings() {
  const { workspaceId } = route.useParams()
  const navigate = useNavigate()
  const { me, role, isAdmin } = useWorkspaceRole(workspaceId)
  const ws = me.workspaces.find((w) => w.id === workspaceId)!
  const [name, setName] = useState(ws.name)

  const rename = useSettingsMutation(
    workspaceId,
    (n: string) => updateWorkspace({ path: { workspace_id: workspaceId }, body: { name: n } }),
    { success: 'Workspace renamed' },
  )
  const leave = useSettingsMutation(
    workspaceId,
    () => removeMember({ path: { workspace_id: workspaceId, user_id: me.user.id } }),
    { success: `You left ${ws.name}`, onSuccess: () => navigate({ to: '/' }) },
  )

  return (
    <SettingsPage title="General" description="Your workspace and your place in it.">
      <Section title="Workspace name">
        {isAdmin ? (
          <form
            className="flex items-end gap-2"
            onSubmit={(e) => {
              e.preventDefault()
              if (name.trim()) rename.mutate(name.trim())
            }}
          >
            <div className="flex flex-1 flex-col gap-1.5">
              <Label htmlFor="ws-name">Name</Label>
              <Input id="ws-name" value={name} onChange={(e) => setName(e.target.value)} />
            </div>
            <Button type="submit" disabled={rename.isPending || !name.trim() || name.trim() === ws.name}>
              Save
            </Button>
          </form>
        ) : (
          <p className="text-sm">{ws.name}</p>
        )}
      </Section>

      <Section title="Your role">
        <p className="text-sm">
          <span className="font-medium">{ROLE_LABELS[role]}</span>
          <span className="text-muted-foreground"> — {ROLE_HELP[role]}</span>
        </p>
        {!isAdmin && (
          <div className="mt-3">
            <ReadOnlyNote>Ask an admin or owner if you need to change workspace settings.</ReadOnlyNote>
          </div>
        )}
      </Section>

      <Section title="Leave workspace" description="Your assigned conversations go back to Unassigned.">
        <ConfirmButton
          variant="outline"
          title={`Leave ${ws.name}?`}
          description="You'll lose access to its conversations until someone invites you again."
          confirmLabel="Leave workspace"
          onConfirm={() => leave.mutate()}
          disabled={leave.isPending}
        >
          Leave workspace
        </ConfirmButton>
      </Section>
    </SettingsPage>
  )
}
