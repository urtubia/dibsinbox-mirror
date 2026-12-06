import { useEffect, useMemo, useRef, useState } from 'react'

import { hasOwnColors, sanitizeEmailHtml } from '@/lib/email'
import { useResolvedTheme } from '@/lib/theme'
import { cn } from '@/lib/utils'

const COLORS = {
  light: { scheme: 'light', text: '#1f1f1f', link: '#c2410c' },
  dark: { scheme: 'dark', text: '#e5e5e5', link: '#fb923c' },
} as const

const frameCss = (theme: keyof typeof COLORS) => `
  :root { color-scheme: ${COLORS[theme].scheme}; }
  html, body { margin: 0; padding: 0; background: transparent; }
  /* flow-root contains child margins, so scrollHeight measures everything */
  body { display: flow-root; }
  body { font: 14px/1.5 system-ui, -apple-system, "Segoe UI", sans-serif; color: ${COLORS[theme].text};
         overflow-wrap: anywhere; }
  img { max-width: 100%; height: auto; }
  table { max-width: 100%; }
  pre { white-space: pre-wrap; }
  a { color: ${COLORS[theme].link}; }
  body.hide-quotes blockquote, body.hide-quotes .gmail_quote, body.hide-quotes .yahoo_quoted,
  body.hide-quotes #appendonsend, body.hide-quotes #divRplyFwdMsg,
  body.hide-quotes #divRplyFwdMsg ~ * { display: none !important; }
`

function srcDoc(body: string, origin: string, theme: keyof typeof COLORS) {
  // The frame can't run scripts (sandbox) and the CSP limits it to images + inline styles.
  const csp = `default-src 'none'; img-src ${origin} https: data:; style-src 'unsafe-inline'; font-src https: data:`
  return `<!doctype html><html><head><meta charset="utf-8">
<meta http-equiv="Content-Security-Policy" content="${csp}">
<base target="_blank"><style>${frameCss(theme)}</style></head><body>${body}</body></html>`
}

/**
 * Renders inbound HTML in a sandboxed iframe (never in the app's DOM), sized to its content.
 * In dark mode, plain emails follow the theme; emails with their own colours stay on a white
 * sheet, since those colours assume a white page.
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
  const appTheme = useResolvedTheme()
  const clean = useMemo(() => sanitizeEmailHtml(html, cidUrls), [html, cidUrls])
  const theme = appTheme === 'dark' && !hasOwnColors(clean) ? 'dark' : 'light'
  const doc = useMemo(() => srcDoc(clean, window.location.origin, theme), [clean, theme])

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

  return (
    <div
      data-email-theme={theme}
      className={cn(appTheme === 'dark' && theme === 'light' && 'rounded-md bg-white p-3')}
    >
      <iframe
        ref={ref}
        title="Email content"
        // No allow-scripts: the email can't run code. allow-same-origin only lets *us* measure it.
        sandbox="allow-same-origin allow-popups allow-popups-to-escape-sandbox"
        referrerPolicy="no-referrer"
        srcDoc={doc}
        style={{ height }}
        className={cn('block w-full border-0 bg-transparent', className)}
      />
    </div>
  )
}
