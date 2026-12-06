import { useMutation, useQuery } from '@tanstack/react-query'
import { getRouteApi } from '@tanstack/react-router'
import { Mail } from 'lucide-react'
import { useState } from 'react'

import { authConfig, requestMagicLink } from '@/api/client'
import { Turnstile } from '@/components/Turnstile'
import { Wordmark } from '@/components/Wordmark'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { safeNext } from '@/lib/session'

const route = getRouteApi('/login')

const ERRORS: Record<string, string> = {
  google_cancelled: 'Google sign-in was cancelled.',
  google_failed: "Google sign-in didn't work. Please try again or use your email.",
  not_invited: "This address isn't invited to DibsInbox. Ask your team admin for an invitation.",
}

export function AuthLayout({ children }: { children: React.ReactNode }) {
  return (
    <div className="flex min-h-screen flex-col items-center justify-center gap-6 bg-muted/40 p-4">
      <Wordmark className="text-xl" />
      <Card className="w-full max-w-sm">{children}</Card>
    </div>
  )
}

export function LoginPage() {
  const { next, error } = route.useSearch()
  const [email, setEmail] = useState('')
  const config = useQuery({ queryKey: ['auth-config'], queryFn: async () => (await authConfig()).data })
  const [captcha, setCaptcha] = useState<string | null>(null)
  const [captchaRound, setCaptchaRound] = useState(0)
  const siteKey = config.data?.turnstile_site_key
  const send = useMutation({
    mutationFn: () =>
      requestMagicLink({
        body: { email, next: safeNext(next), ...(captcha ? { captcha_token: captcha } : {}) },
      }),
    // A CAPTCHA token works once: get a fresh challenge after a failed attempt.
    onError: () => setCaptchaRound((n) => n + 1),
  })

  if (send.isSuccess) {
    return (
      <AuthLayout>
        <CardHeader>
          <Mail className="mb-2 size-6 text-primary" />
          <CardTitle>Check your inbox</CardTitle>
          <CardDescription>
            We sent a sign-in link to <strong className="text-foreground">{email}</strong>. It
            expires in 15 minutes.
          </CardDescription>
        </CardHeader>
        <CardContent>
          <Button variant="ghost" className="px-0" onClick={() => send.reset()}>
            Use a different email
          </Button>
        </CardContent>
      </AuthLayout>
    )
  }

  return (
    <AuthLayout>
      <CardHeader>
        <CardTitle>Sign in</CardTitle>
        <CardDescription>We'll email you a link — no password needed.</CardDescription>
      </CardHeader>
      <CardContent className="flex flex-col gap-4">
        {error && ERRORS[error] && (
          <p role="alert" className="text-sm text-destructive">
            {ERRORS[error]}
          </p>
        )}
        <form
          className="flex flex-col gap-3"
          onSubmit={(e) => {
            e.preventDefault()
            send.mutate()
          }}
        >
          <Label htmlFor="email">Work email</Label>
          <Input
            id="email"
            type="email"
            required
            autoFocus
            autoComplete="email"
            placeholder="you@company.com"
            value={email}
            onChange={(e) => setEmail(e.target.value)}
          />
          {siteKey && (
            <Turnstile siteKey={siteKey} onToken={setCaptcha} resetKey={captchaRound} />
          )}
          {send.isError && (
            <p role="alert" className="text-sm text-destructive">
              {send.error.message}
            </p>
          )}
          <Button type="submit" disabled={send.isPending || (!!siteKey && !captcha)}>
            {send.isPending ? 'Sending…' : 'Email me a sign-in link'}
          </Button>
        </form>
        {config.data?.google_enabled && (
          <>
            <div className="flex items-center gap-3 text-xs text-muted-foreground">
              <span className="h-px flex-1 bg-border" />
              or
              <span className="h-px flex-1 bg-border" />
            </div>
            <Button variant="outline" asChild>
              <a
                href={`/api/auth/google/start?${new URLSearchParams({ next: safeNext(next) })}`}
              >
                Continue with Google
              </a>
            </Button>
          </>
        )}
      </CardContent>
    </AuthLayout>
  )
}
