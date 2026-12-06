import { hasOwnColors, hasQuotedHtml, hasQuotedText, sanitizeEmailHtml } from '@/lib/email'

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

test('tells plain emails from ones with their own colours', () => {
  // Plain: follows the app theme in dark mode.
  expect(hasOwnColors('<div dir="ltr">Hello, <b>which invoice</b>?</div>')).toBe(false)
  expect(
    hasOwnColors('<blockquote style="margin:0 0 0 .8ex;border-left:1px solid rgb(204,204,204);padding-left:1ex">x</blockquote>'),
  ).toBe(false)
  expect(hasOwnColors('<p style="border-left-color: red">x</p>')).toBe(false)
  // Designed: kept on a white sheet.
  expect(hasOwnColors('<table bgcolor="#f4f4f4"><tr><td>x</td></tr></table>')).toBe(true)
  expect(hasOwnColors('<p style="font-size:14px; color: #333">x</p>')).toBe(true)
  expect(hasOwnColors('<div style="background-color:#fff">x</div>')).toBe(true)
  expect(hasOwnColors('<font color="red">x</font>')).toBe(true)
})
