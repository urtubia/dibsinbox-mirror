#!/usr/bin/env node
/**
 * Re-capture the user manual's screenshots (docs/manual/images/) from the running dev stack.
 *
 *   docker compose up -d
 *   docker compose exec api uv run python -m app.cli seed-demo   # once: fictional demo data
 *   cd frontend && npm run manual:screenshots
 *
 * Uses your installed Google Chrome through playwright-core (no browser download).
 * Signs in with real magic links read from Mailpit. Env: BASE_URL (default
 * http://localhost:5173), MAILPIT_URL (default http://localhost:8025), ONLY=name,name to
 * capture a subset, HEADED=1 to watch.
 */
import { mkdir, readFile, writeFile } from 'node:fs/promises'
import os from 'node:os'
import path from 'node:path'
import { fileURLToPath } from 'node:url'

import { chromium } from 'playwright-core'

const BASE = (process.env.BASE_URL ?? 'http://localhost:5173').replace(/\/$/, '')
const MAILPIT = (process.env.MAILPIT_URL ?? 'http://localhost:8025').replace(/\/$/, '')
const ONLY = process.env.ONLY ? new Set(process.env.ONLY.split(',')) : null
const OUT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '../../docs/manual/images')
const VIEWPORT = { width: 1280, height: 800 }
const WORKSPACE = 'Brightside Bikes'
const MAYA = 'maya.chen@example.com'
const SAM = 'sam.rivera@example.com'
const NEWCOMER = 'new.teammate@example.com'

const sleep = (ms) => new Promise((r) => setTimeout(r, ms))
const wanted = (name) => !ONLY || ONLY.has(name)

async function shot(page, name, { clip, fullPage = false } = {}) {
  if (!wanted(name)) return
  await sleep(350) // let menus/transitions settle
  await page.screenshot({ path: path.join(OUT, `${name}.png`), clip, fullPage })
  console.log(`  ✓ ${name}.png`)
}

/** Open a menu; returns the trigger's box (the trigger is hidden from roles while it's open). */
async function openMenu(page, trigger) {
  const box = await trigger.boundingBox()
  await trigger.click()
  await page.getByRole('menu').waitFor()
  return box
}

/** Screenshot just one element (with some padding), e.g. an open menu and its button. */
async function shotOf(page, name, locators, pad = 12) {
  if (!wanted(name)) return
  await sleep(350)
  const boxes = []
  for (const l of locators) boxes.push('boundingBox' in l ? await l.boundingBox() : l)
  const x = Math.max(0, Math.min(...boxes.map((b) => b.x)) - pad)
  const y = Math.max(0, Math.min(...boxes.map((b) => b.y)) - pad)
  const right = Math.min(VIEWPORT.width, Math.max(...boxes.map((b) => b.x + b.width)) + pad)
  const bottom = Math.min(VIEWPORT.height, Math.max(...boxes.map((b) => b.y + b.height)) + pad)
  await shot(page, name, { clip: { x, y, width: right - x, height: bottom - y } })
}

// ------------------------------------------------------------------ sign-in via Mailpit

async function latestLink(email, since) {
  for (let i = 0; i < 40; i++) {
    const res = await fetch(`${MAILPIT}/api/v1/search?query=${encodeURIComponent(`to:${email}`)}`)
    const { messages = [] } = await res.json()
    const fresh = messages.find((m) => new Date(m.Created) >= since)
    if (fresh) {
      const msg = await (await fetch(`${MAILPIT}/api/v1/message/${fresh.ID}`)).json()
      const link = msg.Text.match(/https?:\/\/\S+\/auth\/verify\?token=[\w.-]+/)
      if (link) return link[0].replace(/^https?:\/\/[^/]+/, BASE)
    }
    await sleep(250)
  }
  throw new Error(`no sign-in email for ${email} in Mailpit`)
}

async function signIn(context, email) {
  const page = await context.newPage()
  const since = new Date(Date.now() - 2000)
  await page.goto(`${BASE}/login`)
  await page.getByLabel('Work email').fill(email)
  await page.getByRole('button', { name: 'Email me a sign-in link' }).click()
  await page.getByText('Check your inbox').waitFor()
  await page.goto(await latestLink(email, since))
  await page.waitForURL((u) => !u.pathname.startsWith('/auth/verify'))
  return page
}

/**
 * A browser context signed in as `email`. Sessions are cached in the temp dir so re-runs don't
 * request new sign-in links (they're rate-limited per address).
 */
async function contextFor(email) {
  const file = path.join(os.tmpdir(), `dibsinbox-manual-${email}.json`)
  try {
    const ctx = await newContext({ storageState: JSON.parse(await readFile(file, 'utf8')) })
    const res = await ctx.request.get(`${BASE}/api/me`)
    if (res.ok()) return { ctx, page: await ctx.newPage() }
    await ctx.close()
  } catch {
    // no cached session yet
  }
  const ctx = await newContext()
  const page = await signIn(ctx, email)
  await writeFile(file, JSON.stringify(await ctx.storageState()))
  return { ctx, page }
}

async function api(page, method, url, data) {
  const res = await page.request.fetch(`${BASE}${url}`, {
    method,
    data,
    headers: { 'X-Requested-With': 'fetch' },
  })
  if (!res.ok()) throw new Error(`${method} ${url} -> ${res.status()}`)
  return res.status() === 204 ? null : res.json()
}

async function findConversation(page, ws, subject) {
  const { items } = await api(page, 'GET', `/api/w/${ws}/search?q=${encodeURIComponent(subject)}`)
  const c = items.find((i) => i.subject === subject)
  if (!c) throw new Error(`demo conversation not found: ${subject} (did you run seed-demo?)`)
  return c.number
}

async function typeInComposer(page, text) {
  const editor = page.getByRole('region', { name: 'Composer' }).locator('[contenteditable="true"]')
  await editor.click()
  await page.keyboard.type(text)
}

async function discardDraft(page) {
  const discard = page.getByRole('button', { name: 'Discard draft' })
  if (await discard.isVisible().catch(() => false)) {
    await discard.click()
    await sleep(500)
  }
}

// ------------------------------------------------------------------ main

const browser = await chromium.launch({ channel: 'chrome', headless: !process.env.HEADED })
await mkdir(OUT, { recursive: true })
const newContext = (opts = {}) =>
  browser.newContext({
    viewport: VIEWPORT,
    colorScheme: 'light',
    locale: 'en-US',
    timezoneId: 'America/New_York',
    ...opts,
  })

try {
  // --- signed out
  console.log('Getting started')
  {
    const ctx = await newContext()
    const page = await ctx.newPage()
    await page.goto(`${BASE}/login`)
    await page.getByRole('button', { name: 'Email me a sign-in link' }).waitFor()
    await shot(page, 'sign-in')
    await ctx.close()
    if (wanted('welcome')) {
      const { ctx: newcomer, page: welcome } = await contextFor(NEWCOMER)
      await welcome.goto(`${BASE}/welcome`)
      await welcome.getByRole('button', { name: 'Create workspace' }).waitFor()
      await shot(welcome, 'welcome')
      await newcomer.close()
    }
  }

  const { ctx: maya, page } = await contextFor(MAYA)
  const me = await api(page, 'GET', '/api/me')
  const ws = me.workspaces.find((w) => w.name === WORKSPACE)?.id
  if (!ws) throw new Error(`${MAYA} has no "${WORKSPACE}" workspace; run seed-demo first`)
  const W = `${BASE}/w/${ws}`
  const n = {
    brakes: await findConversation(page, ws, 'Brakes squeaking after service'),
    warranty: await findConversation(page, ws, 'Warranty claim: cracked frame'),
    order: await findConversation(page, ws, "Order #4821 hasn't arrived"),
  }

  // --- inbox
  console.log('Inbox')
  await page.goto(W)
  await page.getByText("Order #4821 hasn't arrived").waitFor()
  await shot(page, 'inbox')
  await page.goto(`${W}?folder=unassigned`)
  await page.getByRole('heading', { name: 'Unassigned', exact: true }).waitFor()
  await shotOf(page, 'sidebar', [page.getByRole('complementary')], 0)
  await page.goto(`${W}?q=refund`)
  await page.getByText('Charged twice for order #4790').waitFor()
  await shot(page, 'search')

  // --- a conversation
  console.log('Conversation')
  await page.goto(`${W}/c/${n.brakes}`)
  await page.getByRole('heading', { name: 'Brakes squeaking after service' }).waitFor()
  await page.getByRole('button', { name: /Show quoted text/ }).first().waitFor()
  await shot(page, 'conversation')

  await page.goto(`${W}/c/${n.order}`)
  const header = page.locator('header').filter({ has: page.getByRole('heading', { level: 1 }) }).last()
  await page.getByRole('button', { name: 'Assign to me' }).waitFor()
  await shotOf(page, 'conversation-header', [header], 0)

  const menu = page.getByRole('menu')
  for (const [name, trigger] of [
    ['assign-menu', page.getByRole('button', { name: /^Assignee:/ })],
    ['snooze-menu', page.getByRole('button', { name: 'Snooze' })],
    ['tags-menu', page.getByRole('button', { name: 'Tags' })],
    ['status-menu', page.getByRole('button', { name: 'More status options' })],
  ]) {
    await shotOf(page, name, [await openMenu(page, trigger), menu])
    await page.keyboard.press('Escape')
  }

  // --- replying
  console.log('Replying')
  const composer = page.getByRole('region', { name: 'Composer' })
  await typeInComposer(page, "Hi Jordan,\n\nSorry about the wait! I've asked the carrier to check on order #4821 and will update you by tomorrow.")
  await page.getByText('Draft saved').waitFor()
  await shotOf(page, 'composer-reply', [composer])

  const composerBox = await composer.boundingBox()
  await openMenu(page, page.getByRole('button', { name: 'More send options' }))
  await shotOf(page, 'send-options', [composerBox, menu])
  await page.keyboard.press('Escape')
  await discardDraft(page)

  const composerBox2 = await composer.boundingBox()
  await openMenu(page, page.getByRole('button', { name: /Saved replies/ }))
  await shotOf(page, 'saved-replies-menu', [composerBox2, menu])
  await page.keyboard.press('Escape')

  await composer.getByRole('tab', { name: 'Note' }).click()
  await typeInComposer(page, 'Carrier says the parcel is stuck in the depot. Following up tomorrow.')
  await shotOf(page, 'composer-note', [composer])
  await page.keyboard.press('ControlOrMeta+a')
  await page.keyboard.press('Backspace')
  await composer.getByRole('tab', { name: 'Reply' }).click()

  // --- Claude's draft
  await page.goto(`${W}/c/${n.warranty}`)
  await page.getByRole('button', { name: 'Edit and send this draft' }).waitFor()
  await shot(page, 'claude-draft')

  // --- teamwork: Sam opens the same conversation and starts replying
  console.log('Teamwork')
  const { ctx: samCtx, page: sam } = await contextFor(SAM)
  await page.goto(`${W}/c/${n.order}`)
  await sam.goto(`${W}/c/${n.order}`)
  await sam.getByRole('region', { name: 'Composer' }).waitFor()
  await typeInComposer(sam, 'Hi Jordan, I')
  await page.getByText(/Sam Rivera is replying/).first().waitFor()
  await typeInComposer(page, 'Hi Jordan')
  await page.getByText(/also replying/).waitFor()
  await shot(page, 'presence')
  await discardDraft(page)
  await discardDraft(sam)
  await samCtx.close()

  // --- keyboard shortcuts
  await page.goto(W)
  await page.getByText("Order #4821 hasn't arrived").waitFor()
  await page.keyboard.press('Shift+Slash')
  await page.getByRole('dialog', { name: 'Keyboard shortcuts' }).waitFor()
  await shot(page, 'shortcuts')
  await page.keyboard.press('Escape')

  // --- settings
  console.log('Settings')
  for (const [name, url, ready] of [
    ['settings-general', 'settings/', 'Workspace name'],
    ['settings-mailboxes', 'settings/mailboxes', 'Forwarding address'],
    ['settings-members', 'settings/members', 'Invite a teammate'],
    ['settings-saved-replies', 'settings/saved-replies', 'Shipping times'],
    ['settings-tags', 'settings/tags', 'All tags'],
    ['settings-connected-apps', 'settings/connected-apps', 'Your connections'],
  ]) {
    if (!wanted(name)) continue
    await page.goto(`${W}/${url}`)
    await page.getByText(ready).first().waitFor()
    await sleep(300)
    // The settings pane scrolls inside the app; grow the window to fit the whole page.
    const height = await page.evaluate(
      () => document.querySelector('main .overflow-y-auto')?.scrollHeight ?? 0,
    )
    await page.setViewportSize({ width: VIEWPORT.width, height: Math.max(VIEWPORT.height, height) })
    await shot(page, name)
    await page.setViewportSize(VIEWPORT)
  }

  // --- connecting Claude: the approval screen (a local test client, nothing leaves this machine)
  if (wanted('consent')) {
    const client = await (
      await fetch(`${BASE}/oauth/register`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ client_name: 'Claude', redirect_uris: ['http://127.0.0.1:33418/callback'] }),
      })
    ).json()
    const q = new URLSearchParams({
      response_type: 'code',
      client_id: client.client_id,
      redirect_uri: 'http://127.0.0.1:33418/callback',
      code_challenge: 'E9Melhoa2OwvFrEMTJguCHaoeK1t8URWbuGJSstw-cM',
      code_challenge_method: 'S256',
      scope: 'inbox:read inbox:write inbox:send offline_access',
      state: 'manual',
    })
    await page.goto(`${BASE}/consent?${q}`)
    await page.getByRole('button', { name: 'Allow' }).waitFor()
    await shot(page, 'consent')
  }

  await maya.close()
} finally {
  await browser.close()
}
console.log(`Saved to ${path.relative(process.cwd(), OUT)}`)
