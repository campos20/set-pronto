// End-to-end smoke test of the built app (pnpm build first). Drives the real window with Playwright:
// import → remove vocals (consent + real model download) → play the result → models and tasks views.
//
//   node scripts/smoke.mjs <audio-file> <work-dir>
//
// Uses its own profile, library and cache under <work-dir>, so the real ones are never touched
// (and it can run next to another instance). Screenshots are
// written to <work-dir>/shots. Reuse the same work-dir to skip the model download next time.
import { mkdirSync } from 'node:fs'
import { join, resolve } from 'node:path'
import { _electron as electron } from 'playwright-core'

const [audio, workArg] = process.argv.slice(2)
if (!audio || !workArg) {
  console.error('usage: node scripts/smoke.mjs <audio-file> <work-dir>')
  process.exit(2)
}
const work = resolve(workArg)
const shots = join(work, 'shots')
mkdirSync(shots, { recursive: true })

const app = await electron.launch({
  args: ['.'],
  cwd: resolve(import.meta.dirname, '..'),
  env: {
    ...process.env,
    SET_PRONTO_USER_DATA_DIR: join(work, 'user-data'),
    SET_PRONTO_LIBRARY_DIR: join(work, 'library'),
    SET_PRONTO_CACHE_DIR: join(work, 'cache')
  }
})
const page = await app.firstWindow()
await page.setViewportSize({ width: 1280, height: 820 })
const shot = async (name) => {
  await page.screenshot({ path: join(shots, `${name}.png`) })
  console.log(`  📸 ${name}`)
}
const step = (msg) => console.log(`→ ${msg}`)

try {
  step('waiting for the backend')
  await page.getByRole('navigation').waitFor({ timeout: 120_000 })
  await shot('01-start')

  step('importing the file (same API the drop zone uses)')
  await page.evaluate(async (path) => {
    const s = await window.setPronto.getBackendState()
    await fetch(`${s.baseUrl}/songs/import`, {
      method: 'POST',
      headers: { 'X-Set-Pronto-Token': s.token, 'Content-Type': 'application/json' },
      body: JSON.stringify({ paths: [path] })
    })
  }, resolve(audio))
  await page.locator('.song-row').first().waitFor({ timeout: 60_000 })
  await page.locator('canvas.waveform').waitFor()
  await shot('02-imported')

  const ready = page.getByText(/Pronto! Ouça o resultado|Done! Listen to the result/)
  if (!(await ready.isVisible())) {
    step('remove vocals')
    await page.getByRole('button', { name: /^(Remover voz|Remove vocals)$/ }).click()
    // The consent dialog only appears when the model is not installed yet.
    const consent = page.getByRole('dialog')
    const asked = await consent
      .waitFor({ state: 'visible', timeout: 5000 })
      .then(() => true)
      .catch(() => false)
    if (asked) {
      await shot('03-consent')
      await consent.getByRole('button', { name: /^(Baixar|Download)/ }).click()
    }
    await page.waitForTimeout(4000)
    await shot('04-processing')
    step('waiting for separation (model download + inference)')
    // Fail fast instead of waiting forever if the job errors out.
    const failed = page.locator('.error-box')
    await Promise.race([
      ready.waitFor({ timeout: 15 * 60_000 }),
      failed.waitFor({ timeout: 15 * 60_000 }).then(async () => {
        throw new Error(`separation failed: ${await failed.innerText()}`)
      })
    ])
  }
  await shot('05-ready')

  step('playing the instrumental')
  await page.getByRole('radio', { name: /^(Sem voz|No vocals)$/ }).click()
  await page.getByRole('button', { name: /^(Tocar|Play)$/ }).click()
  await page.waitForTimeout(2500)
  const t = await page.evaluate(() => document.querySelector('audio')?.currentTime ?? 0)
  if (t < 1) throw new Error(`audio did not play (currentTime=${t})`)
  console.log(`  ▶ playing, t=${t.toFixed(1)}s`)
  await shot('06-playing')
  await page.getByRole('button', { name: /^(Pausar|Pause)$/ }).click()

  step('models and tasks')
  await page.getByRole('button', { name: /^(Modelos de IA|AI models)$/ }).click()
  await page.locator('.model-card').first().waitFor()
  await shot('07-models')
  await page.locator('.jobs-button').click()
  await page.locator('.jobs-panel').waitFor()
  await shot('08-jobs')
  console.log('✓ smoke test passed')
} catch (err) {
  await shot('error').catch(() => {})
  console.error('✗ smoke test failed:', err)
  process.exitCode = 1
} finally {
  await app.close()
}
