import { getRouteApi } from '@tanstack/react-router'

const route = getRouteApi('/_authed/w/$workspaceId/_inbox/c/$number')

/** Right pane: one conversation (full view in #31). */
export function ConversationPage() {
  const { number } = route.useParams()
  return (
    <div className="flex flex-1 items-center justify-center text-sm text-muted-foreground">
      Conversation #{number}
    </div>
  )
}
