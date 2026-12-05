import { hasQuotedHtml, hasQuotedText, sanitizeEmailHtml } from '@/lib/email'

test('sanitizer strips scripts, handlers, forms and frames', () => {
  const dirty = `<p onclick="x()">Hi<script>alert(1)</script></p>
    <img src="https://x.test/a.png" onerror="steal()">
    <form action="https://evil.test"><input name="pw"></form>
    <iframe src="https://evil.test"></iframe><a href="javascript:alert(1)">x</a>
    <style>body{display:none}</style>`
  const clean = sanitizeEmailHtml(dirty)
  expect(clean).not.toMatch(/script|onclick|onerror|<form|<input|<iframe|javascript:|<style/i)
  expect(clean).toContain('https://x.test/a.png')
})

test('inline cid images point at the attachment endpoint', () => {
  const clean = sanitizeEmailHtml('<img src="cid:logo123">', { logo123: '/api/w/w1/attachments/a1' })
  expect(clean).toContain('src="/api/w/w1/attachments/a1"')
})

test('detects quoted history', () => {
  expect(hasQuotedHtml('<p>Hi</p><div class="gmail_quote">On Mon…</div>')).toBe(true)
  expect(hasQuotedHtml('<p>Hi</p>')).toBe(false)
})

test('plain-text quoted history ignores CRLF vs LF', () => {
  const text = 'Hi,\r\n\r\nWhere is my order?\r\n\r\nThanks,\r\nJordan\r\n'
  expect(hasQuotedText(text, 'Hi,\n\nWhere is my order?\n\nThanks,\nJordan')).toBe(false)
  expect(hasQuotedText('Yes!\r\n\r\n> On Mon, Sam wrote:\r\n> Is Tuesday ok?', 'Yes!')).toBe(true)
  expect(hasQuotedText('Hi', '')).toBe(false)
})
