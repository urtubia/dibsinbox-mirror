// Renders the brand SVGs in docs/brand/ to the PNG icons in public/, using your installed
// Google Chrome through playwright-core (no browser download).
//
//   npm run icons
import { readFile } from 'node:fs/promises'
import path from 'node:path'
import { fileURLToPath } from 'node:url'

import { chromium } from 'playwright-core'

const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..')
const brand = path.join(root, '..', 'docs', 'brand')
const out = path.join(root, 'public')

const ICONS = [
  { source: 'icon.svg', file: 'favicon-32.png', size: 32 },
  { source: 'icon-square.svg', file: 'apple-touch-icon.png', size: 180 },
  { source: 'icon.svg', file: 'icon-192.png', size: 192 },
  { source: 'icon.svg', file: 'icon-512.png', size: 512 },
  { source: 'icon-maskable.svg', file: 'icon-maskable-512.png', size: 512 },
]

const browser = await chromium.launch({ channel: 'chrome' })
try {
  const page = await browser.newPage({ deviceScaleFactor: 1 })
  for (const { source, file, size } of ICONS) {
    const svg = await readFile(path.join(brand, source), 'utf8')
    await page.setViewportSize({ width: size, height: size })
    await page.setContent(
      `<style>html,body{margin:0;overflow:hidden;background:transparent}svg{display:block;width:${size}px;height:${size}px}</style>${svg}`,
    )
    await page.locator('svg').screenshot({ path: path.join(out, file), omitBackground: true })
    console.log(`public/${file} (${size}×${size}) ← docs/brand/${source}`)
  }
} finally {
  await browser.close()
}
