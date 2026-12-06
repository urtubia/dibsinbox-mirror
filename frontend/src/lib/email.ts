import DOMPurify from 'dompurify'

const QUOTE_SELECTOR =
  'blockquote, .gmail_quote, .yahoo_quoted, #appendonsend, #divRplyFwdMsg'

/**
 * Sanitize untrusted email HTML: no scripts, forms, iframes or event handlers.
 * Inline images (cid:) are pointed at our attachment endpoint.
 */
export function sanitizeEmailHtml(html: string, cidUrls: Record<string, string> = {}): string {
  const clean = DOMPurify.sanitize(html, {
    WHOLE_DOCUMENT: false,
    FORBID_TAGS: ['style', 'form', 'input', 'button', 'textarea', 'select', 'iframe', 'object', 'embed', 'base', 'link', 'meta'],
    FORBID_ATTR: ['srcset'],
    ALLOW_UNKNOWN_PROTOCOLS: false,
    ADD_URI_SAFE_ATTR: [],
  })
  return clean.replace(/(src=["'])cid:([^"']+)(["'])/gi, (m, a, cid, b) => {
    const url = cidUrls[cid] ?? cidUrls[`<${cid}>`]
    return url ? `${a}${url}${b}` : m
  })
}

export function hasQuotedHtml(html: string): boolean {
  const doc = new DOMParser().parseFromString(html, 'text/html')
  return doc.querySelector(QUOTE_SELECTOR) !== null
}

/** Whether the plain-text body has quoted history (the stripped copy is more than a re-wrap). */
export function hasQuotedText(text: string, stripped: string) {
  // Mail uses CRLF; the stripped copy is normalized to LF, so compare like with like.
  const norm = (s: string) => s.replace(/\r\n?/g, '\n').trim()
  const s = norm(stripped)
  return s.length > 0 && s !== norm(text)
}

/**
 * Whether an email sets its own colours (newsletters, receipts…). Those assume a white page, so
 * they're shown light even in dark mode; plain emails follow the app's theme.
 */
export function hasOwnColors(html: string): boolean {
  return (
    /\sbgcolor\s*=/i.test(html) ||
    /<font\b[^>]*\scolor\s*=/i.test(html) ||
    /style\s*=\s*["'](?:[^"']*[;\s])?(?:color|background(?:-color|-image)?)\s*:/i.test(html) ||
    /\sbackground\s*=/i.test(html)
  )
}
