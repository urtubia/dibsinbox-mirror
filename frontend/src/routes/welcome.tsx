import { useMutation, useQueryClient } from '@tanstack/react-query'
import { useNavigate } from '@tanstack/react-router'
import { useState } from 'react'

import { createMailbox, createWorkspace } from '@/api/client'
import { Button } from '@/components/ui/button'
import { CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { rememberWorkspace, useMe, useSignOut } from '@/lib/session'
import { AuthLayout } from '@/routes/login'

/** First run: create a workspace and its first shared mailbox (when this user may). */
export function WelcomePage() {
  const me = useMe()
  return me.can_create_workspace ? <CreateWorkspace /> : <NoWorkspace />
}

function NoWorkspace() {
  const me = useMe()
  const queryClient = useQueryClient()
  const navigate = useNavigate()
  const signOut = useSignOut()
  return (
    <AuthLayout>
      <CardHeader>
        <CardTitle>You're not part of a workspace yet</CardTitle>
        <CardDescription>
          Ask your team admin to invite <strong className="text-foreground">{me.user.email}</strong>{' '}
          from <em>Settings → Members</em>, then click <em>Check again</em>.
        </CardDescription>
      </CardHeader>
      <CardContent className="flex flex-col gap-2">
        <Button
          variant="outline"
          onClick={async () => {
            await queryClient.invalidateQueries({ queryKey: ['me'] })
            navigate({ to: '/' })
          }}
        >
          Check again
        </Button>
        <Button variant="ghost" onClick={() => signOut.mutate()} disabled={signOut.isPending}>
          Use a different email
        </Button>
      </CardContent>
    </AuthLayout>
  )
}

function CreateWorkspace() {
  const me = useMe()
  const navigate = useNavigate()
  const queryClient = useQueryClient()
  const domain = me.user.email.split('@')[1] ?? 'example.com'
  const [name, setName] = useState('')
  const [mailboxName, setMailboxName] = useState('Support')
  const [fromAddress, setFromAddress] = useState(`support@${domain}`)

  const create = useMutation({
    mutationFn: async () => {
      const ws = (await createWorkspace({ body: { name } })).data
      await createMailbox({
        path: { workspace_id: ws.id },
        body: { name: mailboxName, from_address: fromAddress, from_name: name },
      })
      return ws
    },
    onSuccess: async (ws) => {
      rememberWorkspace(ws.id)
      await queryClient.invalidateQueries({ queryKey: ['me'] })
      navigate({ to: '/w/$workspaceId', params: { workspaceId: ws.id } })
    },
  })

  return (
    <AuthLayout>
      <CardHeader>
        <CardTitle>Set up your team inbox</CardTitle>
        <CardDescription>
          A workspace holds your team, mailboxes and conversations. You can invite teammates next.
        </CardDescription>
      </CardHeader>
      <CardContent>
        <form
          className="flex flex-col gap-4"
          onSubmit={(e) => {
            e.preventDefault()
            create.mutate()
          }}
        >
          <div className="flex flex-col gap-2">
            <Label htmlFor="ws-name">Company or team name</Label>
            <Input
              id="ws-name"
              required
              autoFocus
              placeholder="Acme"
              value={name}
              onChange={(e) => setName(e.target.value)}
            />
          </div>
          <div className="flex flex-col gap-2">
            <Label htmlFor="mb-name">First mailbox</Label>
            <Input
              id="mb-name"
              required
              value={mailboxName}
              onChange={(e) => setMailboxName(e.target.value)}
            />
          </div>
          <div className="flex flex-col gap-2">
            <Label htmlFor="mb-from">Address customers write to</Label>
            <Input
              id="mb-from"
              type="email"
              required
              value={fromAddress}
              onChange={(e) => setFromAddress(e.target.value)}
            />
            <p className="text-xs text-muted-foreground">
              Replies are sent from this address. You'll get a forwarding address for it next.
            </p>
          </div>
          {create.isError && (
            <p role="alert" className="text-sm text-destructive">
              {create.error.message}
            </p>
          )}
          <Button type="submit" disabled={create.isPending}>
            {create.isPending ? 'Creating…' : 'Create workspace'}
          </Button>
        </form>
      </CardContent>
    </AuthLayout>
  )
}
