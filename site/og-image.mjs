// Renders the social preview image of each language (site/assets/og-<language>.jpg, 1200×630) from the
// page's own hero. Run it after changing the hero or the screenshots, with Google Chrome installed:
//
//   node site/og-image.mjs && node site/build.mjs
import { existsSync, writeFileSync } from 'node:fs'
import { createRequire } from 'node:module'
import { join } from 'node:path'
import { pathToFileURL } from 'node:url'
import { languages } from './languages.mjs'

const og = (code) => join(import.meta.dirname, `assets/og-${code}.jpg`)
for (const { code } of languages) if (!existsSync(og(code))) writeFileSync(og(code), '') // build.mjs requires it
await import('./build.mjs')

const { chromium } = createRequire(join(import.meta.dirname, '../apps/desktop/package.json'))('playwright-core')
const browser = await chromium.launch({ channel: 'chrome' })
const page = await browser.newPage({ viewport: { width: 1200, height: 630 } })
for (const [i, { code }] of languages.entries()) {
  await page.goto(pathToFileURL(join(import.meta.dirname, 'dist', i === 0 ? '' : code.toLowerCase(), 'index.html')).href)
  await page.addStyleTag({
    content: `.section-links, .langs, #cta, .note { display: none !important }
      .hero-grid { height: 560px; padding-block: 0 !important; align-content: center } h1 { font-size: 50px !important }`
  })
  await page.evaluate(() => document.fonts.ready)
  await page.screenshot({ path: og(code), type: 'jpeg', quality: 88 })
}
await browser.close()
