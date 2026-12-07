// Renders the brand SVGs in docs/brand/ to the PNG icons in public/, using your installed
// Google Chrome through playwright-core (no browser download).
//
//   npm run icons
import { copyFile, readFile, writeFile } from 'node:fs/promises'
import path from 'node:path'
import { fileURLToPath } from 'node:url'

import { chromium } from 'playwright-core'

const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..')
const brand = path.join(root, '..', 'docs', 'brand')
const out = path.join(root, 'public')
// The landing page (../landing) uses the same icons.
const landing = path.join(root, '..', 'landing', 'public')
const LANDING_FILES = ['favicon.svg', 'favicon.ico', 'favicon-32.png', 'apple-touch-icon.png', 'icon-192.png', 'icon-512.png']

const ICONS = [
  { source: 'icon.svg', file: 'favicon-32.png', size: 32 },
  { source: 'icon-square.svg', file: 'apple-touch-icon.png', size: 180 },
  { source: 'icon.svg', file: 'icon-192.png', size: 192 },
  { source: 'icon.svg', file: 'icon-512.png', size: 512 },
  { source: 'icon-maskable.svg', file: 'icon-maskable-512.png', size: 512 },
]

// Images only the landing page uses, rendered straight into landing/public.
const LANDING_IMAGES = [
  // Link previews (Open Graph / X): 1200×630 is what Slack, X, LinkedIn and others expect.
  { source: 'og-image.svg', file: 'og-image.png', width: 1200, height: 630 },
]

// Sizes packed into favicon.ico (PNG-compressed entries, supported by every current browser).
// Crawlers such as Google's favicon service ask for /favicon.ico first.
const ICO_SIZES = [16, 32, 48]

/** Build an .ico file from PNG images: 6-byte header, a 16-byte entry per image, then the PNGs. */
function ico(pngs) {
  const header = Buffer.alloc(6 + 16 * pngs.length)
  header.writeUInt16LE(0, 0) // reserved
  header.writeUInt16LE(1, 2) // type: icon
  header.writeUInt16LE(pngs.length, 4)
  let offset = header.length
  pngs.forEach(({ size, data }, i) => {
    const e = 6 + 16 * i
    header.writeUInt8(size >= 256 ? 0 : size, e) // width
    header.writeUInt8(size >= 256 ? 0 : size, e + 1) // height
    header.writeUInt16LE(1, e + 4) // colour planes
    header.writeUInt16LE(32, e + 6) // bits per pixel
    header.writeUInt32LE(data.length, e + 8)
    header.writeUInt32LE(offset, e + 12)
    offset += data.length
  })
  return Buffer.concat([header, ...pngs.map((p) => p.data)])
}

const browser = await chromium.launch({ channel: 'chrome' })
try {
  const page = await browser.newPage({ deviceScaleFactor: 1 })
  const render = async (source, size, height = size) => {
    const svg = await readFile(path.join(brand, source), 'utf8')
    await page.setViewportSize({ width: size, height })
    await page.setContent(
      `<style>html,body{margin:0;overflow:hidden;background:transparent}svg{display:block;width:${size}px;height:${height}px}</style>${svg}`,
    )
    return page.locator('svg').screenshot({ omitBackground: true })
  }
  for (const { source, file, size } of ICONS) {
    await writeFile(path.join(out, file), await render(source, size))
    console.log(`public/${file} (${size}×${size}) ← docs/brand/${source}`)
  }
  const pngs = []
  for (const size of ICO_SIZES) pngs.push({ size, data: await render('icon.svg', size) })
  await writeFile(path.join(out, 'favicon.ico'), ico(pngs))
  console.log(`public/favicon.ico (${ICO_SIZES.join(', ')}) ← docs/brand/icon.svg`)
  for (const { source, file, width, height } of LANDING_IMAGES) {
    await writeFile(path.join(landing, file), await render(source, width, height))
    console.log(`landing/public/${file} (${width}×${height}) ← docs/brand/${source}`)
  }
} finally {
  await browser.close()
}
for (const file of LANDING_FILES) await copyFile(path.join(out, file), path.join(landing, file))
console.log(`landing/public: ${LANDING_FILES.join(', ')}`)
