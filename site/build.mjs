// Builds the website (GitHub Pages) into site/dist: one static page per app language, plus sitemap and
// 404. No dependencies. Each language has its own URL, because search engines index each translation
// separately (translating in the browser would leave them with a single language).
//
//   node site/build.mjs      (SITE_URL overrides the public address, e.g. for a custom domain)
import { cpSync, existsSync, mkdirSync, readFileSync, rmSync, writeFileSync } from 'node:fs'
import { dirname, join } from 'node:path'
import { languages } from './languages.mjs'

const here = import.meta.dirname
const dist = join(here, 'dist')
const SITE = (process.env.SITE_URL ?? 'https://campos20.github.io/set-pronto').replace(/\/*$/, '/')
const REPO = 'https://github.com/campos20/set-pronto'
const SPONSOR = 'https://github.com/sponsors/campos20' // same account as .github/FUNDING.yml
const latest = (file) => `${REPO}/releases/latest/download/${file}`
const PLATFORMS = [
  { id: 'mac', os: 'Mac', file: 'Set-Pronto-mac.dmg', code: 'xattr -cr "/Applications/Set Pronto.app"' },
  { id: 'windows', os: 'Windows', file: 'Set-Pronto-windows.exe' },
  { id: 'linux', os: 'Linux', file: 'Set-Pronto-linux.AppImage', deb: 'Set-Pronto-linux.deb' }
]
// Keys applied in the demo setlist (see apps/desktop/scripts/site-screenshots.mjs).
const DEMO_KEYS = [null, '+2', null, '−3']

const css = readFileSync(join(here, 'style.css'), 'utf8')
const esc = (s) => String(s).replace(/[&<>"]/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' })[c])
const fill = (s, vars) => s.replace(/\{(\w+)\}/g, (_, k) => vars[k])

// ---- load and check the translations: every app language must be here, with the same content
const shape = (v) => (v && typeof v === 'object' ? Object.entries(v).flatMap(([k, x]) => shape(x).map((p) => `${k}.${p}`)) : [''])
const pages = languages.map(({ code, label }, i) => {
  const file = join(here, 'locales', `${code}.json`)
  if (!existsSync(file)) throw new Error(`The app supports ${code}, but site/locales/${code}.json is missing`)
  // The app's default language lives at the root; the others at /<code>/.
  const path = i === 0 ? '' : `${code.toLowerCase()}/`
  return { code, label, path, url: SITE + path, base: i === 0 ? './' : '../', t: JSON.parse(readFileSync(file, 'utf8')) }
})
for (const page of pages) {
  const [a, b] = [shape(pages[0].t), shape(page.t)]
  const diff = [...a.filter((k) => !b.includes(k)), ...b.filter((k) => !a.includes(k))]
  if (diff.length) throw new Error(`site/locales/${page.code}.json differs from ${pages[0].code}.json: ${diff.join(', ')}`)
  for (const { shot } of page.t.features.items) {
    for (const w of [1120, 2240]) {
      const image = `assets/shots/${page.code}/${shot}-${w}.webp`
      if (!existsSync(join(here, image))) throw new Error(`site/${image} is missing (pnpm --filter desktop site-screenshots)`)
    }
  }
  if (!existsSync(join(here, `assets/flags/${page.code}.svg`))) throw new Error(`site/assets/flags/${page.code}.svg is missing`)
  if (!existsSync(join(here, `assets/og-${page.code}.jpg`))) throw new Error(`site/assets/og-${page.code}.jpg is missing (node site/og-image.mjs)`)
}
// Visitors whose language has no page get English.
const fallback = pages.find((p) => p.code === 'en') ?? pages[0]
const alternates = [...pages.map((p) => [p.t.hreflang, p.url]), ['x-default', fallback.url]]

// ---- page
const image = ({ base, code }, shot, alt, attrs) =>
  `<img src="${base}assets/shots/${code}/${shot}-1120.webp" srcset="${base}assets/shots/${code}/${shot}-1120.webp 1120w, ${base}assets/shots/${code}/${shot}-2240.webp 2240w" width="1120" height="720" alt="${esc(alt)}" ${attrs}>`

function structuredData({ t, url, code }) {
  const data = {
    '@context': 'https://schema.org',
    '@graph': [
      { '@type': 'WebSite', '@id': `${SITE}#website`, name: 'Set Pronto', url: SITE, inLanguage: pages.map((p) => p.code) },
      {
        '@type': 'SoftwareApplication',
        '@id': `${SITE}#app`,
        name: 'Set Pronto',
        url,
        description: t.meta.description,
        applicationCategory: 'MultimediaApplication',
        operatingSystem: 'macOS 14+, Windows, Linux',
        offers: { '@type': 'Offer', price: '0', priceCurrency: 'USD' },
        isAccessibleForFree: true,
        license: `${REPO}/blob/main/LICENSE`,
        downloadUrl: `${url}#download`,
        sameAs: REPO,
        inLanguage: pages.map((p) => p.code),
        featureList: t.features.items.map((f) => f.title),
        image: `${SITE}assets/icon-512.png`,
        screenshot: t.features.items.map((f) => `${SITE}assets/shots/${code}/${f.shot}-2240.webp`)
      },
      {
        '@type': 'FAQPage',
        '@id': `${url}#faq`,
        inLanguage: code,
        mainEntity: t.faq.items.map(([q, a]) => ({ '@type': 'Question', name: q, acceptedAnswer: { '@type': 'Answer', text: a } }))
      }
    ]
  }
  return JSON.stringify(data).replace(/</g, '\\u003c')
}

const head = ({ code, base }, title, extra) => `<!doctype html>
<html lang="${code}">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>${esc(title)}</title>
${extra}
<meta name="theme-color" content="#3138c9">
<link rel="icon" href="${base}assets/icon-96.png" type="image/png" sizes="96x96">
<link rel="apple-touch-icon" href="${base}assets/icon-180.png">
<style>${css.replaceAll('{{base}}', base)}</style>
</head>`

// Flags are images: Windows has no flag emoji.
const langName = ({ base }, { code, label }) => `<img src="${base}assets/flags/${code}.svg" width="24" height="17" alt=""><span>${esc(label)}</span>`

const langLinks = (page) =>
  pages
    .map((p) => `<li><a href="${page.base}${p.path}" hreflang="${p.t.hreflang}" lang="${p.code}"${p === page ? ' aria-current="page"' : ''}>${langName(page, p)}</a></li>`)
    .join('')

function render(page) {
  const { t, base, url, code } = page
  const og = `${SITE}assets/og-${code}.jpg`
  const live = t.features.items.find((f) => f.shot === 'live')
  const meta = [
    `<meta name="description" content="${esc(t.meta.description)}">`,
    '<meta name="robots" content="index, follow, max-image-preview:large">',
    // Proves to Google Search Console that the site is ours. Google checks it again: do not remove.
    '<meta name="google-site-verification" content="98VVBJ2p8yZAZu3KdeRcptvoNCb1dG4lmeNFiB5wafI">',
    `<link rel="canonical" href="${url}">`,
    ...alternates.map(([lang, href]) => `<link rel="alternate" hreflang="${lang}" href="${href}">`),
    '<meta property="og:type" content="website">',
    '<meta property="og:site_name" content="Set Pronto">',
    `<meta property="og:title" content="${esc(t.meta.title)}">`,
    `<meta property="og:description" content="${esc(t.meta.description)}">`,
    `<meta property="og:url" content="${url}">`,
    `<meta property="og:locale" content="${t.ogLocale}">`,
    ...pages.filter((p) => p !== page).map((p) => `<meta property="og:locale:alternate" content="${p.t.ogLocale}">`),
    `<meta property="og:image" content="${og}">`,
    '<meta property="og:image:width" content="1200">',
    '<meta property="og:image:height" content="630">',
    `<meta property="og:image:alt" content="${esc(live.alt)}">`,
    '<meta name="twitter:card" content="summary_large_image">',
    `<link rel="preload" href="${base}assets/fonts/archivo-800.woff2" as="font" type="font/woff2" crossorigin>`,
    `<script type="application/ld+json">${structuredData(page)}</script>`
  ].join('\n')

  return `${head(page, t.meta.title, meta)}
<body>
<a class="skip" href="#main">${esc(t.nav.skip)}</a>
<div class="hero"><header class="wrap">
<a class="brand" href="./"><img src="${base}assets/icon-96.png" width="40" height="40" alt="">Set Pronto</a>
<nav class="section-links" aria-label="${esc(t.nav.label)}">
<a href="#features">${esc(t.nav.features)}</a>
<a href="#download">${esc(t.nav.download)}</a>
<a href="#faq">${esc(t.nav.faq)}</a>
</nav>
<nav aria-label="${esc(t.nav.language)}"><details class="langs"><summary><span class="sr-only">${esc(t.nav.language)}: </span>${langName(page, page)}</summary><ul>${langLinks(page)}</ul></details></nav>
</header></div>
<main id="main">
<div class="hero"><div class="wrap hero-grid">
<div>
<h1>${esc(t.hero.title)}</h1>
<p class="lead">${esc(t.hero.lead)}</p>
<a class="btn" id="cta" href="#download" data-label="${esc(t.hero.ctaFor)}">${esc(t.hero.cta)}</a>
<p class="note">${esc(t.hero.note)}</p>
</div>
<div class="stage">
${image(page, 'live', live.alt, 'fetchpriority="high" sizes="(max-width: 860px) 92vw, 680px"')}
<div class="paper" aria-hidden="true"><b>${esc(t.demo.setlist)}</b><ol>${t.demo.songs
    .map((s, i) => `<li>${esc(s)}${DEMO_KEYS[i] ? ` <small>${esc(t.hero.paperKey)} ${DEMO_KEYS[i]}</small>` : ''}</li>`)
    .join('')}</ol></div>
</div>
</div></div>
<section class="features wrap" id="features">
<h2>${esc(t.features.title)}</h2>
${t.features.items
  .map(
    (f) => `<article class="feature" id="${f.id}">
<div>
<h3>${esc(f.title)}</h3>
<p>${esc(f.body)}</p>${f.points ? `\n<ul>${f.points.map((p) => `<li>${esc(p)}</li>`).join('')}</ul>` : ''}
</div>
${image(page, f.shot, f.alt, `${f.shot === 'live' ? '' : 'class="crop" '}loading="lazy" decoding="async" sizes="(max-width: 600px) 140vw, (max-width: 860px) 92vw, 680px"`)}
</article>`
  )
  .join('\n')}
</section>
<section class="trust"><div class="wrap">
<h2>${esc(t.trust.title)}</h2>
<p class="lead">${esc(t.trust.body)}</p>
<dl>${t.trust.facts.map(([k, v]) => `<div><dt>${esc(k)}</dt><dd>${esc(v)}</dd></div>`).join('')}</dl>
</div></section>
<section class="download wrap" id="download">
<h2>${esc(t.download.title)}</h2>
<p>${esc(t.download.lead)}</p>
<div class="platforms">
${PLATFORMS.map(({ id, os, file, code: cmd, deb }) => {
  const p = t.download.platforms[id]
  return `<div>
<h3>${os}</h3>
<p>${esc(p.needs)}</p>
<a class="btn" data-os="${id}" href="${latest(file)}">${esc(fill(t.download.button, { os }))}</a>${deb ? `\n<p class="alt"><a href="${latest(deb)}">${esc(t.download.deb)}</a></p>` : ''}
<p>${esc(p.first)}</p>${cmd ? `\n<code>${esc(cmd)}</code>` : ''}${p.after ? `\n<p>${esc(p.after)}</p>` : ''}
</div>`
}).join('\n')}
</div>
<p class="why">${esc(t.download.why)}</p>
</section>
<section class="story" id="why-free"><div class="wrap">
<h2>${esc(t.story.title)}</h2>
<div>
${t.story.paragraphs.map((p) => `<p>${esc(p)}</p>`).join('\n')}
<p class="ask">${esc(t.story.sponsorText)}</p>
<a class="btn" href="${SPONSOR}">${esc(t.story.sponsor)}</a>
</div>
</div></section>
<section class="faq" id="faq"><div class="wrap">
<h2>${esc(t.faq.title)}</h2>
<div>
${t.faq.items.map(([q, a], i) => `<details${i === 0 ? ' open' : ''}><summary><h3>${esc(q)}</h3></summary><p>${esc(a)}</p></details>`).join('\n')}
</div>
</div></section>
</main>
<footer><div class="wrap">
<strong>Set Pronto</strong>
<a href="${SPONSOR}">${esc(t.footer.sponsor)}</a>
<a href="${REPO}">${esc(t.footer.source)}</a>
<a href="${REPO}#using-it">${esc(t.footer.guide)}</a>
<a href="${REPO}/issues">${esc(t.footer.issues)}</a>
<a href="${REPO}/blob/main/LICENSE">${esc(t.footer.license)}</a>
</div></footer>
<script>
// The language menu opens without JavaScript; this closes it on Escape or when the visitor moves elsewhere.
{
  const langs = document.querySelector('.langs')
  const closeOutside = (e) => { if (!langs.contains(e.target)) langs.open = false }
  document.addEventListener('click', closeOutside)
  document.addEventListener('focusin', closeOutside)
  langs.addEventListener('keydown', (e) => {
    if (e.key !== 'Escape' || !langs.open) return
    langs.open = false
    langs.querySelector('summary').focus()
  })
}
// Point the main button at the visitor's system. Phones and tablets keep the link to all downloads.
{
  const ua = navigator.userAgent
  const os = /Android|iPhone|iPad|Mobile|CrOS/.test(ua) || navigator.maxTouchPoints > 1 && /Mac/.test(ua) ? null
    : /Mac/.test(ua) ? 'mac' : /Windows/.test(ua) ? 'windows' : /Linux/.test(ua) ? 'linux' : null
  const link = os && document.querySelector('[data-os=' + os + ']')
  const cta = document.getElementById('cta')
  if (link) {
    cta.textContent = cta.dataset.label.replace('{os}', { mac: 'Mac', windows: 'Windows', linux: 'Linux' }[os])
    // The download starts and the page moves to the first-run instructions for that system.
    cta.addEventListener('click', () => setTimeout(() => link.click(), 50))
  }
}
</script>
</body>
</html>
`
}

// GitHub Pages serves 404.html at any depth, so its links are absolute.
function notFound() {
  const root = { ...pages[0], base: SITE }
  return `${head(root, 'Set Pronto', '<meta name="robots" content="noindex">')}
<body><main class="wrap" style="padding-block:4rem">
${pages.map((p) => `<section lang="${p.code}" style="margin-bottom:3rem"><h1>${esc(p.t.notFound.title)}</h1><p>${esc(p.t.notFound.body)} <a href="${p.url}">Set Pronto</a></p></section>`).join('\n')}
</main></body></html>
`
}

const sitemap = `<?xml version="1.0" encoding="UTF-8"?>
<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9" xmlns:xhtml="http://www.w3.org/1999/xhtml">
${pages
  .map((p) => `<url><loc>${p.url}</loc>${alternates.map(([lang, href]) => `<xhtml:link rel="alternate" hreflang="${lang}" href="${href}"/>`).join('')}</url>`)
  .join('\n')}
</urlset>
`

rmSync(dist, { recursive: true, force: true })
const write = (path, content) => {
  mkdirSync(dirname(join(dist, path)), { recursive: true })
  writeFileSync(join(dist, path), content)
}
for (const page of pages) write(`${page.path}index.html`, render(page))
write('404.html', notFound())
write('sitemap.xml', sitemap)
cpSync(join(here, 'assets'), join(dist, 'assets'), { recursive: true })
console.log(`site/dist: ${pages.map((p) => p.url).join(' ')}`)
