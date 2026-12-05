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
