import { useMutation, useQueryClient } from '@tanstack/react-query'
import { getRouteApi, Link, useNavigate } from '@tanstack/react-router'
import { useEffect, useRef } from 'react'

import { verifyMagicLink } from '@/api/client'
import { Button } from '@/components/ui/button'
import { CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { AuthLayout } from '@/routes/login'

const route = getRouteApi('/auth/verify')

/** The emailed link lands here; we POST the token so link scanners can't burn it. */
export function VerifyPage() {
  const { token } = route.useSearch()
  const navigate = useNavigate()
  const queryClient = useQueryClient()
  const started = useRef(false)
  const verify = useMutation({
    mutationFn: async () => (await verifyMagicLink({ body: { token: token ?? '' } })).data,
    onSuccess: async (data) => {
      await queryClient.invalidateQueries({ queryKey: ['me'] })
      navigate({ to: data.next, replace: true })
    },
  })

  useEffect(() => {
    if (!started.current && token) {
      started.current = true
      verify.mutate()
    }
  }, [token, verify])

  if (!token || verify.isError) {
    return (
      <AuthLayout>
        <CardHeader>
          <CardTitle>That link didn't work</CardTitle>
          <CardDescription>
            {verify.error?.message ?? 'The sign-in link is incomplete.'} Links expire after 15
            minutes and work once.
          </CardDescription>
        </CardHeader>
        <CardContent>
          <Button asChild>
            <Link to="/login">Get a new link</Link>
          </Button>
        </CardContent>
      </AuthLayout>
    )
  }
  return (
    <AuthLayout>
      <CardHeader className="pb-6">
        <CardTitle>Signing you in…</CardTitle>
      </CardHeader>
    </AuthLayout>
  )
}
