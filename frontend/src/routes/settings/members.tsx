import { useQuery } from '@tanstack/react-query'
import { getRouteApi } from '@tanstack/react-router'
import { useState } from 'react'

import { changeRole, invite, removeMember, revokeInvite, type Role } from '@/api/client'
import { ConfirmButton, NativeSelect, ReadOnlyNote, Section, SettingsPage } from '@/components/settings/kit'
import { UserAvatar } from '@/components/UserAvatar'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { formatDateTime } from '@/lib/conversation'
import { membersQuery } from '@/lib/inbox'
import { invitesQuery, ROLE_HELP, ROLE_LABELS, useSettingsMutation, useWorkspaceRole } from '@/lib/settings'

const route = getRouteApi('/_authed/w/$workspaceId/settings/members')

function RoleOptions({ allowOwner }: { allowOwner: boolean }) {
  return (
    <>
      <option value="member">{ROLE_LABELS.member}</option>
      <option value="admin">{ROLE_LABELS.admin}</option>
      {allowOwner && <option value="owner">{ROLE_LABELS.owner}</option>}
    </>
  )
}

function InviteForm({ workspaceId, isOwner }: { workspaceId: string; isOwner: boolean }) {
  const [email, setEmail] = useState('')
  const [role, setRole] = useState<Role>('member')
  const send = useSettingsMutation(
    workspaceId,
    () => invite({ path: { workspace_id: workspaceId }, body: { email: email.trim(), role } }),
    {
      success: `Invitation sent to ${email.trim()}`,
      onSuccess: () => setEmail(''),
    },
  )
  return (
    <form
      className="flex flex-wrap items-end gap-2"
      onSubmit={(e) => {
        e.preventDefault()
        if (email.trim()) send.mutate()
      }}
    >
      <div className="flex min-w-60 flex-1 flex-col gap-1.5">
        <Label htmlFor="invite-email">Email</Label>
        <Input
          id="invite-email"
          type="email"
          required
          placeholder="teammate@yourcompany.com"
          value={email}
          onChange={(e) => setEmail(e.target.value)}
        />
      </div>
      <div className="flex flex-col gap-1.5">
        <Label htmlFor="invite-role">Role</Label>
        <NativeSelect id="invite-role" value={role} onChange={(e) => setRole(e.target.value as Role)}>
          <RoleOptions allowOwner={isOwner} />
        </NativeSelect>
      </div>
      <Button type="submit" disabled={send.isPending}>
        Send invitation
      </Button>
      <p className="w-full text-xs text-muted-foreground">{ROLE_HELP[role]}.</p>
    </form>
  )
}

export function MembersSettings() {
  const { workspaceId } = route.useParams()
  const { me, isAdmin, isOwner } = useWorkspaceRole(workspaceId)
  const members = useQuery(membersQuery(workspaceId))
  const invites = useQuery(invitesQuery(workspaceId))

  const setRole = useSettingsMutation(
    workspaceId,
    (v: { userId: string; role: Role }) =>
      changeRole({ path: { workspace_id: workspaceId, user_id: v.userId }, body: { role: v.role } }),
    { success: 'Role updated' },
  )
  const remove = useSettingsMutation(
    workspaceId,
    (v: { userId: string; name: string }) =>
      removeMember({ path: { workspace_id: workspaceId, user_id: v.userId } }),
    { success: (_r, v) => `Removed ${v.name}` },
  )
  const revoke = useSettingsMutation(
    workspaceId,
    (inviteId: string) => revokeInvite({ path: { workspace_id: workspaceId, invite_id: inviteId } }),
    { success: 'Invitation revoked' },
  )

  return (
    <SettingsPage title="Members" description="People who can work in this workspace.">
      {isAdmin ? (
        <Section title="Invite a teammate" description="They get an email with a sign-in link.">
          <InviteForm workspaceId={workspaceId} isOwner={isOwner} />
        </Section>
      ) : (
        <ReadOnlyNote>Only admins and owners can invite people or change roles.</ReadOnlyNote>
      )}

      <Section title={`Members (${members.data?.length ?? 0})`}>
        <ul className="-my-2 divide-y">
          {members.data?.map((m) => {
            const name = m.user.name || m.user.email
            const isMe = m.user.id === me.user.id
            // Only owners can grant or take away the owner role.
            const canEdit = isAdmin && !isMe && (isOwner || m.role !== 'owner')
            return (
              <li key={m.user.id} className="flex items-center gap-3 py-2">
                <UserAvatar name={name} url={m.user.avatar_url} />
                <div className="min-w-0 flex-1">
                  <p className="truncate text-sm font-medium">
                    {name}
                    {isMe && <span className="font-normal text-muted-foreground"> (you)</span>}
                  </p>
                  <p className="truncate text-xs text-muted-foreground">{m.user.email}</p>
                </div>
                {canEdit ? (
                  <>
                    <NativeSelect
                      aria-label={`Role for ${name}`}
                      value={m.role}
                      onChange={(e) => setRole.mutate({ userId: m.user.id, role: e.target.value as Role })}
                    >
                      <RoleOptions allowOwner={isOwner} />
                    </NativeSelect>
                    <ConfirmButton
                      variant="ghost"
                      size="sm"
                      title={`Remove ${name}?`}
                      description="Their assigned conversations go back to Unassigned. You can invite them again later."
                      confirmLabel="Remove"
                      onConfirm={() => remove.mutate({ userId: m.user.id, name })}
                    >
                      Remove
                    </ConfirmButton>
                  </>
                ) : (
                  <span className="text-sm text-muted-foreground">{ROLE_LABELS[m.role]}</span>
                )}
              </li>
            )
          })}
        </ul>
      </Section>

      {(invites.data?.length ?? 0) > 0 && (
        <Section title="Pending invitations">
          <ul className="-my-2 divide-y">
            {invites.data?.map((inv) => (
              <li key={inv.id} className="flex items-center gap-3 py-2">
                <div className="min-w-0 flex-1">
                  <p className="truncate text-sm">{inv.email}</p>
                  <p className="text-xs text-muted-foreground">
                    {ROLE_LABELS[inv.role]} · invited {formatDateTime(inv.created_at)}
                  </p>
                </div>
                {isAdmin && (
                  <Button variant="ghost" size="sm" onClick={() => revoke.mutate(inv.id)}>
                    Revoke
                  </Button>
                )}
              </li>
            ))}
          </ul>
        </Section>
      )}
    </SettingsPage>
  )
}
