import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { ChevronDown, MessageSquareText, TriangleAlert, Paperclip, StickyNote, Trash2, X } from 'lucide-react'
import { forwardRef, useCallback, useEffect, useImperativeHandle, useRef, useState } from 'react'
import { toast } from 'sonner'

import {
  type AttachmentBrief,
  addNote,
  type ConversationDetailOut,
  type ConversationStatus,
  deleteDraft,
  listSavedReplies,
  renderSavedReply,
  saveDraft,
  send,
  uploadAttachment,
} from '@/api/client'
import { EditorToolbar, RichTextArea } from '@/components/RichTextEditor'
import { usePresence, useReportPresence } from '@/hooks/useRealtime'
import { useRichTextEditor } from '@/hooks/useRichTextEditor'
import { Button } from '@/components/ui/button'
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuLabel,
  DropdownMenuTrigger,
} from '@/components/ui/dropdown-menu'
import { findMyDraft, formatBytes } from '@/lib/conversation'
import { wsKey } from '@/lib/inbox'
import { useMe } from '@/lib/session'
import { cn } from '@/lib/utils'

export type ComposerMode = 'reply' | 'note'

export type ComposerHandle = {
  focus: (mode: ComposerMode) => void
  load: (html: string) => void
}

const AUTOSAVE_MS = 800

function textToHtml(text: string) {
  const esc = (s: string) =>
    s.replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;')
  return text
    .split(/\n{2,}/)
    .map((p) => `<p>${esc(p).replace(/\n/g, '<br>')}</p>`)
    .join('')
}

function parseEmails(value: string) {
  return value
    .split(/[,;\s]+/)
    .map((e) => e.trim())
    .filter(Boolean)
    .map((email) => ({ email }))
}

export const Composer = forwardRef<
  ComposerHandle,
  { workspaceId: string; conversation: ConversationDetailOut }
>(function Composer({ workspaceId, conversation }, ref) {
  const me = useMe()
  const queryClient = useQueryClient()
  const ref_ = String(conversation.number)
  const existing = findMyDraft(conversation, me.user.id)
  const [mode, setMode] = useState<ComposerMode>('reply')
  const [draftId, setDraftId] = useState<string | undefined>(existing?.id)
  const [cc, setCc] = useState((existing?.cc ?? []).map((a) => a.email).join(', '))
  const [showCc, setShowCc] = useState(Boolean(existing?.cc?.length))
  const [attachments, setAttachments] = useState<AttachmentBrief[]>(existing?.attachments ?? [])
  const [html, setHtml] = useState(existing?.body_html ?? '')
  const [saveState, setSaveState] = useState<'idle' | 'saving' | 'saved'>(existing ? 'saved' : 'idle')
  const timer = useRef<ReturnType<typeof setTimeout> | null>(null)
  const fileInput = useRef<HTMLInputElement>(null)
  const submitRef = useRef<() => void>(() => {})

  // Presence: "replying" while a reply has content, so teammates see it and don't double-answer.
  const replying = mode === 'reply' && (html !== '' || attachments.length > 0)
  useReportPresence(conversation.id, replying ? 'replying' : 'viewing')
  const othersReplying = usePresence(conversation.id, me.user.id).filter((u) => u.state === 'replying')

  const editor = useRichTextEditor({
    content: existing?.body_html ?? '',
    placeholder: mode === 'reply' ? 'Write a reply…' : 'Add an internal note for your team…',
    onChange: setHtml,
    onSubmit: () => submitRef.current(),
  })

  const invalidate = useCallback(
    () => queryClient.invalidateQueries({ queryKey: wsKey(workspaceId) }),
    [queryClient, workspaceId],
  )

  // Latest values for saving, so the save function stays stable across renders.
  const latest = useRef({ html, cc, showCc, attachments, draftId })
  latest.current = { html, cc, showCc, attachments, draftId }

  const persist = useCallback(async () => {
    const v = latest.current
    if (!v.html && v.attachments.length === 0) return v.draftId
    setSaveState('saving')
    const { data } = await saveDraft({
      path: { workspace_id: workspaceId, ref: ref_ },
      body: {
        body_html: v.html || '<p></p>',
        cc: v.showCc ? parseEmails(v.cc) : [],
        attachment_ids: v.attachments.map((a) => a.id),
        draft_id: v.draftId,
      },
    })
    latest.current.draftId = data.id
    setDraftId(data.id)
    setSaveState('saved')
    return data.id
  }, [ref_, workspaceId])

  // Autosave reply drafts while typing.
  useEffect(() => {
    if (mode !== 'reply') return
    if (timer.current) clearTimeout(timer.current)
    if (!html && attachments.length === 0) return
    timer.current = setTimeout(() => {
      persist().catch((e: Error) => {
        setSaveState('idle')
        toast.error(`Draft not saved: ${e.message}`)
      })
    }, AUTOSAVE_MS)
    return () => {
      if (timer.current) clearTimeout(timer.current)
    }
  }, [html, cc, showCc, attachments, mode, persist])

  const reset = () => {
    editor?.commands.clearContent(true)
    setHtml('')
    setDraftId(undefined)
    setAttachments([])
    setCc('')
    setShowCc(false)
    setSaveState('idle')
  }

  const sendReply = useMutation({
    mutationFn: async (statusAfter?: ConversationStatus) => {
      if (timer.current) clearTimeout(timer.current)
      const id = await persist()
      if (!id) throw new Error('Write a reply first')
      const { data } = await send({
        path: { workspace_id: workspaceId, message_id: id },
        body: { status_after: statusAfter ?? null },
      })
      return data
    },
    onSuccess: (msg) => {
      if (msg.state === 'failed') {
        toast.error(`Reply not sent: ${msg.error ?? 'unknown error'}`)
      } else {
        toast.success('Reply sent')
        reset()
      }
      invalidate()
    },
    onError: (e) => toast.error(e.message),
  })

  const postNote = useMutation({
    mutationFn: async () =>
      (await addNote({ path: { workspace_id: workspaceId, ref: ref_ }, body: { body_html: html } }))
        .data,
    onSuccess: () => {
      editor?.commands.clearContent(true)
      setHtml('')
      invalidate()
    },
    onError: (e) => toast.error(e.message),
  })

  const discard = useMutation({
    mutationFn: async () => {
      if (timer.current) clearTimeout(timer.current)
      if (draftId) await deleteDraft({ path: { workspace_id: workspaceId, message_id: draftId } })
    },
    onSuccess: () => {
      reset()
      invalidate()
    },
  })

  const upload = useMutation({
    mutationFn: async (files: File[]) =>
      Promise.all(
        files.map(
          async (file) =>
            (await uploadAttachment({ path: { workspace_id: workspaceId }, body: { file } })).data,
        ),
      ),
    onSuccess: (added) =>
      setAttachments((prev) => [
        ...prev,
        ...added.map((a) => ({ ...a, content_id: a.content_id ?? null })),
      ]),
    onError: (e) => toast.error(`Upload failed: ${e.message}`),
  })

  const savedReplies = useQuery({
    queryKey: [...wsKey(workspaceId), 'saved-replies', conversation.mailbox.id],
    queryFn: async () =>
      (
        await listSavedReplies({
          path: { workspace_id: workspaceId },
          query: { mailbox_id: conversation.mailbox.id },
        })
      ).data,
    enabled: mode === 'reply',
  })

  const insertSavedReply = async (id: string) => {
    try {
      const { data } = await renderSavedReply({
        path: { workspace_id: workspaceId, saved_reply_id: id },
        query: { conversation: ref_ },
      })
      editor?.chain().focus().insertContent(textToHtml(data.body)).run()
    } catch (e) {
      toast.error((e as Error).message)
    }
  }

  const busy = sendReply.isPending || postNote.isPending
  const empty = !html
  submitRef.current = () => {
    if (busy || empty) return
    if (mode === 'reply') sendReply.mutate(undefined)
    else postNote.mutate()
  }

  useImperativeHandle(
    ref,
    () => ({
      focus: (m) => {
        setMode(m)
        editor?.commands.focus('end')
      },
      load: (content) => {
        setMode('reply')
        editor?.commands.setContent(content, { emitUpdate: true })
        editor?.commands.focus('end')
      },
    }),
    [editor],
  )

  const to = existing?.to?.length
    ? existing.to
    : conversation.contact
      ? [{ email: conversation.contact.email, name: conversation.contact.name }]
      : []

  return (
    <section
      aria-label="Composer"
      className={cn(
        'm-2 mt-0 rounded-lg border md:m-4 md:mt-0 bg-background shadow-xs focus-within:ring-2 focus-within:ring-ring/30',
        mode === 'note' && 'border-yellow-300 bg-yellow-50/60 dark:border-yellow-700/50 dark:bg-yellow-950/20',
      )}
    >
      <div className="flex items-center gap-1 border-b px-2 py-1.5">
        <div role="tablist" className="flex gap-1">
          <button
            role="tab"
            type="button"
            aria-selected={mode === 'reply'}
            onClick={() => setMode('reply')}
            className={cn(
              'flex items-center gap-1.5 rounded px-2 py-1 text-xs font-medium text-muted-foreground',
              mode === 'reply' && 'bg-accent text-foreground',
            )}
          >
            <MessageSquareText className="size-3.5" /> Reply
          </button>
          <button
            role="tab"
            type="button"
            aria-selected={mode === 'note'}
            onClick={() => setMode('note')}
            className={cn(
              'flex items-center gap-1.5 rounded px-2 py-1 text-xs font-medium text-muted-foreground',
              mode === 'note' && 'bg-yellow-200/60 text-foreground dark:bg-yellow-900/40',
            )}
          >
            <StickyNote className="size-3.5" /> Note
          </button>
        </div>
        <div className="ml-auto">
          <EditorToolbar editor={editor} />
        </div>
      </div>
      {mode === 'reply' && (
        <div className="flex items-center gap-2 border-b px-3 py-1.5 text-xs text-muted-foreground">
          <span>To</span>
          <span className="flex-1 truncate text-foreground">
            {to.map((a) => (a.name ? `${a.name} <${a.email}>` : a.email)).join(', ') || '—'}
          </span>
          {showCc ? (
            <label className="flex items-center gap-1">
              Cc
              <input
                aria-label="Cc"
                className="w-40 rounded border bg-transparent px-1.5 py-0.5 text-base text-foreground outline-none md:w-56 md:text-xs"
                value={cc}
                onChange={(e) => setCc(e.target.value)}
                placeholder="name@example.com"
              />
            </label>
          ) : (
            <button type="button" className="hover:text-foreground" onClick={() => setShowCc(true)}>
              Cc
            </button>
          )}
        </div>
      )}
      {mode === 'reply' && othersReplying.length > 0 && (
        <p
          role="alert"
          className="flex items-center gap-2 border-b bg-amber-50 px-3 py-1.5 text-xs text-amber-900 dark:bg-amber-950/40 dark:text-amber-200"
        >
          <TriangleAlert className="size-3.5 shrink-0" />
          {othersReplying.map((u) => u.name).join(', ')} {othersReplying.length > 1 ? 'are' : 'is'} also
          replying to this conversation. Check with them before sending.
        </p>
      )}
      <RichTextArea editor={editor} label={mode === 'reply' ? 'Reply' : 'Note'} />
      {attachments.length > 0 && (
        <ul className="flex flex-wrap gap-2 px-3 pb-2">
          {attachments.map((a) => (
            <li
              key={a.id}
              className="flex items-center gap-1.5 rounded-md border px-2 py-1 text-xs"
            >
              <Paperclip className="size-3.5" />
              <span className="max-w-40 truncate">{a.filename}</span>
              <span className="text-muted-foreground">{formatBytes(a.size)}</span>
              <button
                type="button"
                aria-label={`Remove ${a.filename}`}
                onClick={() => setAttachments((prev) => prev.filter((x) => x.id !== a.id))}
              >
                <X className="size-3.5" />
              </button>
            </li>
          ))}
        </ul>
      )}
      <div className="flex items-center gap-2 border-t px-2 py-1.5">
        {mode === 'reply' ? (
          <>
            <input
              ref={fileInput}
              type="file"
              multiple
              hidden
              aria-label="Attach files"
              onChange={(e) => {
                const files = Array.from(e.target.files ?? [])
                if (files.length) upload.mutate(files)
                e.target.value = ''
              }}
            />
            <Button
              variant="ghost"
              size="sm"
              disabled={upload.isPending}
              onClick={() => fileInput.current?.click()}
            >
              <Paperclip /> {upload.isPending ? 'Uploading…' : 'Attach'}
            </Button>
            <DropdownMenu>
              <DropdownMenuTrigger asChild>
                <Button variant="ghost" size="sm">
                  Saved replies <ChevronDown />
                </Button>
              </DropdownMenuTrigger>
              <DropdownMenuContent align="start" className="max-h-72 w-64 overflow-y-auto">
                {savedReplies.data?.length ? (
                  savedReplies.data.map((r) => (
                    <DropdownMenuItem key={r.id} onSelect={() => insertSavedReply(r.id)}>
                      <span className="truncate">{r.title}</span>
                    </DropdownMenuItem>
                  ))
                ) : (
                  <DropdownMenuLabel>No saved replies yet</DropdownMenuLabel>
                )}
              </DropdownMenuContent>
            </DropdownMenu>
            <span className="ml-auto text-xs whitespace-nowrap text-muted-foreground" aria-live="polite">
              {saveState === 'saving' ? 'Saving…' : saveState === 'saved' ? 'Draft saved' : ''}
            </span>
            {draftId && (
              <Button
                variant="ghost"
                size="icon"
                aria-label="Discard draft"
                title="Discard draft"
                onClick={() => discard.mutate()}
              >
                <Trash2 />
              </Button>
            )}
            <div className="flex">
              <Button
                size="sm"
                className="rounded-r-none"
                disabled={busy || empty}
                onClick={() => sendReply.mutate(undefined)}
                title="Send (⌘↵)"
              >
                {sendReply.isPending ? 'Sending…' : 'Send'}
              </Button>
              <DropdownMenu>
                <DropdownMenuTrigger asChild>
                  <Button
                    size="sm"
                    aria-label="More send options"
                    className="rounded-l-none border-l border-primary-foreground/20 px-2"
                    disabled={busy || empty}
                  >
                    <ChevronDown />
                  </Button>
                </DropdownMenuTrigger>
                <DropdownMenuContent align="end">
                  <DropdownMenuItem onSelect={() => sendReply.mutate('pending')}>
                    Send and mark pending
                  </DropdownMenuItem>
                  <DropdownMenuItem onSelect={() => sendReply.mutate('closed')}>
                    Send and close
                  </DropdownMenuItem>
                </DropdownMenuContent>
              </DropdownMenu>
            </div>
          </>
        ) : (
          <Button
            size="sm"
            className="ml-auto bg-yellow-500 text-black hover:bg-yellow-500/90"
            disabled={busy || empty}
            onClick={() => postNote.mutate()}
            title="Add note (⌘↵)"
          >
            {postNote.isPending ? 'Adding…' : 'Add note'}
          </Button>
        )}
      </div>
    </section>
  )
})
