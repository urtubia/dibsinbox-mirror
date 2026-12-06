import { useEffect, useMemo, useRef, useState } from 'react'

import { sanitizeEmailHtml } from '@/lib/email'
import { cn } from '@/lib/utils'

const FRAME_CSS = `
  :root { color-scheme: light; }
  html, body { margin: 0; padding: 0; background: transparent; }
  /* flow-root contains child margins, so scrollHeight measures everything */
  body { display: flow-root; }
  body { font: 14px/1.5 system-ui, -apple-system, "Segoe UI", sans-serif; color: #1f1f1f;
         overflow-wrap: anywhere; }
  img { max-width: 100%; height: auto; }
  table { max-width: 100%; }
  pre { white-space: pre-wrap; }
  a { color: #c2410c; }
  body.hide-quotes blockquote, body.hide-quotes .gmail_quote, body.hide-quotes .yahoo_quoted,
  body.hide-quotes #appendonsend, body.hide-quotes #divRplyFwdMsg,
  body.hide-quotes #divRplyFwdMsg ~ * { display: none !important; }
`

function srcDoc(body: string, origin: string) {
  // The frame can't run scripts (sandbox) and the CSP limits it to images + inline styles.
  const csp = `default-src 'none'; img-src ${origin} https: data:; style-src 'unsafe-inline'; font-src https: data:`
  return `<!doctype html><html><head><meta charset="utf-8">
<meta http-equiv="Content-Security-Policy" content="${csp}">
<base target="_blank"><style>${FRAME_CSS}</style></head><body>${body}</body></html>`
}

/**
 * Renders inbound HTML in a sandboxed iframe (never in the app's DOM), sized to its content.
 * Always light, whatever the app's theme.
 */
export function EmailFrame({
  html,
  cidUrls,
  showQuoted,
  className,
}: {
  html: string
  cidUrls?: Record<string, string>
  showQuoted: boolean
  className?: string
}) {
  const ref = useRef<HTMLIFrameElement>(null)
  const [height, setHeight] = useState(40)
  const doc = useMemo(
    () => srcDoc(sanitizeEmailHtml(html, cidUrls), window.location.origin),
    [html, cidUrls],
  )

  useEffect(() => {
    const frame = ref.current
    if (!frame) return
    let observer: ResizeObserver | undefined
    const measure = () => {
      const body = frame.contentDocument?.body
      if (!body) return
      body.classList.toggle('hide-quotes', !showQuoted)
      setHeight(Math.max(20, body.scrollHeight + 4))
    }
    const onLoad = () => {
      measure()
      const body = frame.contentDocument?.body
      if (body && typeof ResizeObserver !== 'undefined') {
        observer = new ResizeObserver(measure)
        observer.observe(body)
      }
    }
    frame.addEventListener('load', onLoad)
    if (frame.contentDocument?.readyState === 'complete') onLoad()
    return () => {
      frame.removeEventListener('load', onLoad)
      observer?.disconnect()
    }
  }, [doc, showQuoted])

  // Senders write their HTML for a white page, so the email stays light in dark mode too,
  // shown as a white sheet.
  return (
    <div className="dark:rounded-md dark:bg-white dark:p-3">
      <iframe
        ref={ref}
        title="Email content"
        // No allow-scripts: the email can't run code. allow-same-origin only lets *us* measure it.
        sandbox="allow-same-origin allow-popups allow-popups-to-escape-sandbox"
        referrerPolicy="no-referrer"
        srcDoc={doc}
        style={{ height }}
        className={cn('block w-full border-0 bg-white', className)}
      />
    </div>
  )
}
