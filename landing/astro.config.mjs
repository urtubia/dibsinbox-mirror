// @ts-check
import sitemap from '@astrojs/sitemap'
import tailwindcss from '@tailwindcss/vite'
import { defineConfig } from 'astro/config'

// The landing page's own address (canonical URLs, sitemap, Open Graph).
const site = process.env.SITE_URL || 'https://dibsinbox.com'

export default defineConfig({
  site,
  integrations: [sitemap()],
  vite: { plugins: [tailwindcss()] },
})
