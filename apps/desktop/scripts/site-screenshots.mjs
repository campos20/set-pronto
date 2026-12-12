// Takes the website's screenshots (site/assets/shots/<language>/*.webp) in every app language, by
// driving the built app with synthesized demo songs. Run it when the UI changes, then commit them.
//
//   pnpm --filter desktop build && pnpm --filter desktop site-screenshots <work-dir> [language...]
//
// Needs cwebp (brew install webp / apt install webp). Like smoke.mjs it uses its own profile, library
// and cache under <work-dir>; reuse the work-dir to skip the model downloads (~170 MB) next time.
import { execFileSync } from 'node:child_process'
import { mkdirSync, readFileSync, rmSync } from 'node:fs'
import { join, resolve } from 'node:path'
import { _electron as electron } from 'playwright-core'

const [workArg, ...only] = process.argv.slice(2)
if (!workArg) {
  console.error('usage: node scripts/site-screenshots.mjs <work-dir> [language...]')
  process.exit(2)
}
const root = resolve(import.meta.dirname, '../../..')
const { languages } = await import(join(root, 'site/languages.mjs'))
const json = (path) => JSON.parse(readFileSync(join(root, path), 'utf8'))
const python = join(root, 'backend/.venv', process.platform === 'win32' ? 'Scripts/python.exe' : 'bin/python')

for (const { code } of languages.filter((l) => !only.length || only.includes(l.code))) {
  console.log(`→ ${code}`)
  await capture(code)
}

async function capture(lang) {
  const ui = json(`apps/desktop/src/renderer/src/i18n/${lang}.json`)
  const { demo } = json(`site/locales/${lang}.json`)
  const work = join(resolve(workArg), lang)
  const out = join(root, 'site/assets/shots', lang)
  for (const dir of ['user-data', 'library', 'songs']) rmSync(join(work, dir), { recursive: true, force: true })
  mkdirSync(work, { recursive: true })
  mkdirSync(out, { recursive: true })
  execFileSync(python, [join(import.meta.dirname, 'site-songs.py'), join(work, 'songs'), ...demo.songs])

  const app = await electron.launch({
    args: ['.', '--force-device-scale-factor=2'],
    cwd: resolve(import.meta.dirname, '..'),
    env: {
      ...process.env,
      SET_PRONTO_USER_DATA_DIR: join(work, 'user-data'),
      SET_PRONTO_LIBRARY_DIR: join(work, 'library'),
      SET_PRONTO_CACHE_DIR: join(resolve(workArg), 'cache') // the models are the same in every language
    }
  })
  try {
    const page = await app.firstWindow()
    await page.setViewportSize({ width: 1120, height: 720 })
    const shot = async (name) => {
      const png = join(work, `${name}.png`)
      await page.screenshot({ path: png })
      for (const width of [1120, 2240]) {
        execFileSync('cwebp', ['-quiet', '-q', '82', '-resize', String(width), '0', png, '-o', join(out, `${name}-${width}.webp`)])
      }
      console.log(`  📸 ${name}`)
    }
    const button = (name) => page.getByRole('button', { name, exact: true })
    const songRow = (i) => page.locator('.song-row', { hasText: demo.songs[i] })
    const tab = (name) => page.getByRole('tab', { name, exact: true })
    const api = (method, path, body) =>
      page.evaluate(
        async ([method, path, body]) => {
          const s = await window.setPronto.getBackendState()
          const res = await fetch(`${s.baseUrl}${path}`, {
            method,
            headers: { 'X-Set-Pronto-Token': s.token, 'Content-Type': 'application/json' },
            body: body && JSON.stringify(body)
          })
          if (!res.ok) throw new Error(`${method} ${path}: ${res.status} ${await res.text()}`)
          return res.status === 204 ? null : res.json()
        },
        [method, path, body]
      )
    const until = async (what, check) => {
      for (let i = 0; i < 1800; i++) {
        const failed = (await api('GET', '/jobs')).find((j) => j.status === 'failed')
        if (failed) throw new Error(`${what}: ${JSON.stringify(failed)}`)
        if (await check()) return
        await page.waitForTimeout(500)
      }
      throw new Error(`timed out: ${what}`)
    }

    await page.getByRole('navigation').waitFor({ timeout: 120_000 })
    await page.evaluate((code) => localStorage.setItem('set-pronto.language', code), lang)
    await page.reload()
    await button(ui.nav.library).waitFor({ timeout: 60_000 })

    // Newest first in the library, so import backwards: the list then reads in setlist order.
    const byTitle = async (i) => (await api('GET', '/songs')).find((s) => s.title === demo.songs[i])
    for (let i = demo.songs.length - 1; i >= 0; i--) {
      await api('POST', '/songs/import', { paths: [join(work, 'songs', `${demo.songs[i]}.wav`)] })
      await until('import', async () => Boolean(await byTitle(i)))
    }
    const ids = []
    for (let i = 0; i < demo.songs.length; i++) ids.push((await byTitle(i)).id)
    await api('PATCH', `/songs/${ids[0]}`, { separation_mode: 'stems', stem_volumes: { vocals: 0.35, bass: 0 } })
    await api('PATCH', `/songs/${ids[1]}`, { pitch_semitones: 2, tempo_ratio: 0.95 })
    await api('PATCH', `/songs/${ids[2]}`, { separation_mode: 'original' })
    await api('PATCH', `/songs/${ids[3]}`, { pitch_semitones: -3 })
    const setlist = await api('POST', '/setlists', { name: demo.setlist })
    await api('PATCH', `/setlists/${setlist.id}`, { between_songs: 'auto', gap_s: 3 })
    await api('PUT', `/setlists/${setlist.id}/items`, { items: ids.map((song_id) => ({ song_id })) })
    const prepare = async () => {
      await api('POST', `/setlists/${setlist.id}/prepare`, { allow_download: true })
      await until('prepare', async () => {
        const s = await api('GET', `/setlists/${setlist.id}`)
        return s.ready_count === s.item_count
      })
    }
    await prepare()
    await page.reload()

    await songRow(0).click()
    await tab(ui.song_tabs.vocals).click()
    await button(ui.player.play).click()
    await page.waitForFunction(() => /^0:1[2-9]/.test(document.querySelector('.transport .lcd')?.textContent ?? ''), null, { timeout: 60_000 })
    await shot('mixer')
    await button(ui.player.pause).click()

    await songRow(1).click()
    await tab(ui.song_tabs.pitch).click()
    await page.locator('#tempo').waitFor()
    await page.waitForTimeout(1500)
    await shot('key')

    await tab(ui.song_tabs.info).click()
    await page.locator('.info-key').nth(1).waitFor({ timeout: 60_000 })
    await shot('info')

    await songRow(2).click()
    await tab(ui.song_tabs.edit).click()
    const timeline = page.locator('canvas.timeline')
    await timeline.waitFor({ timeout: 60_000 })
    await page.waitForTimeout(6000) // beat detection, so that cuts snap
    const box = await timeline.boundingBox()
    const cursor = (x) => page.mouse.click(box.x + box.width * x, box.y + box.height * 0.6)
    await cursor(0.09)
    await button(`⇤ ${ui.editor.trim_start}`).click()
    await cursor(0.5)
    await page.keyboard.press('s')
    await cursor(0.62)
    await page.keyboard.press('s')
    await cursor(0.56)
    await page.keyboard.press('Delete')
    await cursor(0.88)
    await button(ui.editor.end_fade).click()
    await page.getByText(new RegExp(`${ui.editor.saved}$`)).waitFor()
    await cursor(0.3)
    await shot('edit')

    const sheet = join(work, `${demo.songs[0]}.musicxml`)
    await api('POST', `/songs/${ids[0]}/leadsheet`, { dest_path: sheet, allow_download: true })
    await until('lead sheet', async () => (await byTitle(0)).leadsheet.status === 'done')
    await songRow(0).click()
    await tab(ui.song_tabs.sheet).click()
    await button(ui.leadsheet.open).waitFor()
    // The file name is enough: the full path is this machine's temporary folder.
    await page.locator('.path').evaluate((el, name) => (el.textContent = name), `${demo.songs[0]}.musicxml`)
    await shot('leadsheet')

    await songRow(0).click()
    await button(ui.practice.open).click()
    const heard = (key) => page.waitForFunction((k) => document.querySelector('.practice')?.dataset.heard === k, key, { timeout: 120_000 })
    await heard('0:100')
    const wave = await page.locator('.practice-canvas').boundingBox()
    await page.mouse.move(wave.x + wave.width * 0.46, wave.y + wave.height * 0.6)
    await page.mouse.down()
    await page.mouse.move(wave.x + wave.width * 0.58, wave.y + wave.height * 0.6, { steps: 5 })
    await page.mouse.up()
    await button('75%').click()
    await page.keyboard.press('Space')
    await heard('0:75')
    await page.waitForFunction(() => !document.querySelector('.practice .progress'), null, { timeout: 180_000 })
    await page.waitForTimeout(3000)
    await shot('practice')
    await button(`← ${ui.practice.back}`).click()

    await prepare() // the third song was edited
    await button(ui.nav.setlists).click()
    await page.locator('.song-row', { hasText: demo.setlist }).click()
    await page.getByText(ui.setlists.ready).waitFor()
    await shot('setlist')

    await button(`▶ ${ui.setlists.play_show}`).click()
    await page.locator('.live').waitFor()
    await page.keyboard.press('Space')
    await page.waitForFunction(() => Number(document.querySelector('.live')?.dataset.position ?? 0) > 42, null, { timeout: 90_000 })
    await shot('live')
  } finally {
    await app.close()
  }
}
