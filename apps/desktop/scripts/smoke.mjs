// End-to-end smoke test of the built app (pnpm build first). Drives the real window with Playwright:
// import → learn the song (loop, half speed) → remove vocals (consent + real model download) → play the result → … → separate the
// instruments, mix them, play the show with the live mixer, export the stems → models and tasks views.
//
//   node scripts/smoke.mjs <audio-file> <work-dir>
//
// Uses its own profile, library and cache under <work-dir>, so the real ones are never touched
// (and it can run next to another instance). Screenshots are
// written to <work-dir>/shots. Reuse the same work-dir to skip the model download next time.
import { chmodSync, mkdirSync, readFileSync, writeFileSync } from 'node:fs'
import { dirname, join, resolve } from 'node:path'
import { _electron as electron } from 'playwright-core'

const [audio, workArg] = process.argv.slice(2)
if (!audio || !workArg) {
  console.error('usage: node scripts/smoke.mjs <audio-file> <work-dir>')
  process.exit(2)
}
const work = resolve(workArg)
const shots = join(work, 'shots')
mkdirSync(shots, { recursive: true })

// YouTube without the network: the backend prefers an "updated" downloader in the cache, so the test
// suite's fake yt-dlp goes there (run by the backend's own Python).
const backend = resolve(import.meta.dirname, '../../../backend')
const python = join(backend, '.venv', process.platform === 'win32' ? 'Scripts/python.exe' : 'bin/python')
const fakeYtdlp = join(work, 'cache', 'bin', process.platform === 'win32' ? 'yt-dlp.exe' : 'yt-dlp')
mkdirSync(dirname(fakeYtdlp), { recursive: true })
writeFileSync(fakeYtdlp, readFileSync(join(backend, 'tests', 'fake_ytdlp.py'), 'utf8').replace('#!/usr/bin/env python3', `#!${python}`))
chmodSync(fakeYtdlp, 0o755)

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
const api = (method, path, body) =>
  page.evaluate(
    async ([method, path, body]) => {
      const s = await window.setPronto.getBackendState()
      const res = await fetch(`${s.baseUrl}${path}`, {
        method,
        headers: { 'X-Set-Pronto-Token': s.token, ...(body ? { 'Content-Type': 'application/json' } : {}) },
        body: body ? JSON.stringify(body) : undefined
      })
      return res.status === 204 ? null : res.json()
    },
    [method, path, body]
  )
// The show player publishes its position (it plays through Web Audio, not <audio> elements).
const livePosition = () => page.evaluate(() => Number(document.querySelector('.live')?.dataset.position ?? 0))
const waitLivePosition = (seconds) =>
  page.waitForFunction((s) => Number(document.querySelector('.live')?.dataset.position ?? 0) > s, seconds, { timeout: 30_000 })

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

  step('learn the song: repeat a part at half speed, nothing prepared first')
  await page.getByRole('button', { name: /^(Tirar a música|Learn this song)$/ }).click()
  {
    const practice = page.locator('.practice')
    const position = async () => Number(await practice.getAttribute('data-position'))
    const waitHeard = (key) =>
      page.waitForFunction((k) => document.querySelector('.practice')?.dataset.heard === k, key, { timeout: 2 * 60_000 })
    await waitHeard('0:100')
    const canvas = await page.locator('.practice-canvas').boundingBox()
    const y = canvas.y + canvas.height / 2
    await page.mouse.move(canvas.x + canvas.width * 0.3, y)
    await page.mouse.down()
    await page.mouse.move(canvas.x + canvas.width * 0.4, y, { steps: 5 })
    await page.mouse.up()
    const start = await position()
    if (start <= 0) throw new Error('the cursor did not go to the start of the loop')
    await page.keyboard.press('Space')
    await page.getByRole('button', { name: '50%', exact: true }).click()
    await waitHeard('0:50')
    const before = await position()
    await page.waitForTimeout(2000)
    const played = (await position()) - before
    // Negative when the loop wrapped around meanwhile.
    if (played > 0 && Math.abs(played - 1) > 0.35) throw new Error(`half speed: ${played.toFixed(2)} s of song in 2 s`)
    if ((await position()) < start - 0.1) throw new Error('playing outside the loop')
    await page.waitForFunction(() => !document.querySelector('.practice .progress'), null, { timeout: 3 * 60_000 })
    await shot('02b-practice')
    await practice.getByRole('button', { name: /^← (Músicas|Songs)$/ }).click()
    const song = (await api('GET', '/songs'))[0]
    if (!song.practice.loop || song.practice.tempo_ratio !== 0.5 || song.tempo_ratio !== 1) {
      throw new Error(`practice settings: ${JSON.stringify(song.practice)}, show tempo ${song.tempo_ratio}`)
    }
  }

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

  step('key and tempo: +2 semitones, 90%')
  await page.getByRole('tab', { name: /^(Tom e andamento|Key and tempo)$/ }).click()
  const up = page.getByRole('button', { name: /^(Subir o tom|Raise the key)$/ })
  await up.click()
  await up.click()
  await page.locator('#tempo').fill('90')
  await page.getByRole('button', { name: /^▶ (Ouvir prévia|Listen to preview)/ }).click()
  await page.locator('.preview audio').waitFor()
  await page.waitForFunction(() => (document.querySelector('.preview audio')?.currentTime ?? 0) > 0.5, null, { timeout: 30_000 })
  await shot('07-pitch-preview')
  await page.getByRole('button', { name: /^(Aplicar|Apply)$/ }).click()

  step('editor')
  await page.getByRole('tab', { name: /^(Editar|Edit)$/ }).click()
  await page.locator('canvas.timeline').waitFor({ timeout: 5 * 60_000 })
  const box = await page.locator('canvas.timeline').boundingBox()
  // place the cursor at ~40%, split; at ~80%, end the song there with a fade
  await page.mouse.click(box.x + box.width * 0.4, box.y + box.height * 0.6)
  await page.keyboard.press('s')
  await page.mouse.click(box.x + box.width * 0.8, box.y + box.height * 0.6)
  await page.getByRole('button', { name: /^(Final com fade|Fade-out ending)$/ }).click()
  await page.keyboard.press(process.platform === 'darwin' ? 'Meta+z' : 'Control+z')
  await page.keyboard.press(process.platform === 'darwin' ? 'Meta+Shift+z' : 'Control+Shift+z')
  await page.getByText(/^(Duração final|Final length)/).waitFor()
  await page.getByText(/(Salvo|Saved)$/).waitFor({ timeout: 10_000 })
  await shot('08-editor')

  step('render the final version')
  await page.getByRole('button', { name: /^(Gerar e ouvir|Render and listen)$/ }).click()
  await page.locator('.final-audio').last().waitFor({ timeout: 5 * 60_000 })
  const finalDuration = await page.waitForFunction(() => {
    const a = [...document.querySelectorAll('audio.final-audio')].pop()
    return a && isFinite(a.duration) && a.duration > 0 ? a.duration : null
  }, null, { timeout: 30_000 })
  const finalSeconds = await finalDuration.jsonValue()
  console.log(`  final version: ${finalSeconds.toFixed(1)} s`)
  // Ended at 80% of the timeline (song length / 0.9 tempo); snapping may move it a little.
  const timeline = (await page.evaluate(() => document.querySelector('.editor .lcd')?.textContent ?? '')).match(/\/\s*(\d+:\d{2})/)[1]
  const [m, sec] = timeline.trim().split(':').map(Number)
  const expected = 0.8 * (m * 60 + sec)
  if (Math.abs(finalSeconds - expected) > 1.5) throw new Error(`final length ${finalSeconds}s, expected ≈${expected.toFixed(1)}s`)
  await shot('09-final')

  step('lead sheet: chords to MusicXML (the save dialog is native, so through the API)')
  {
    const song = (await api('GET', '/songs'))[0]
    const sheetDir = join(work, 'leadsheets')
    mkdirSync(sheetDir, { recursive: true })
    const destPath = join(sheetDir, 'smoke.musicxml')
    const { job_id } = await api('POST', `/songs/${song.id}/leadsheet`, { dest_path: destPath, allow_download: true })
    await page.getByRole('tab', { name: /^(Partitura|Lead sheet)$/ }).click()
    await page.getByRole('button', { name: /^(Abrir partitura|Open lead sheet)$/ }).waitFor({ timeout: 5 * 60_000 })
    const job = (await api('GET', '/jobs')).find((j) => j.id === job_id)
    if (job?.status !== 'done' || !readFileSync(destPath, 'utf8').includes('<harmony>')) {
      throw new Error(`lead sheet: ${JSON.stringify(job)}`)
    }
    console.log(`  lead sheet: ${job.result.bars} bars in ${job.result.time_signature}, key ${job.result.key}`)
    await page.locator('section[aria-labelledby="leadsheet-title"] details.advanced summary').click()
    await page.getByRole('combobox', { name: /^(Fórmula de compasso|Time signature)$/ }).waitFor()
    await shot('09b-leadsheet')
  }

  step('song information: key and tempo, as recorded and in the show')
  await page.getByRole('tab', { name: /^(Informações|Information)$/ }).click()
  await page.locator('.info-key').nth(1).waitFor({ timeout: 60_000 })
  console.log(`  key: ${(await page.locator('.info-key').allInnerTexts()).join(' → ')}`)
  await shot('09c-info')
  await page.getByRole('button', { name: /^(Corrigir|Correct)$/ }).click()
  await page.getByRole('combobox', { name: /^(Escolha o tom|Choose the key)$/ }).selectOption('0:minor')
  await page.waitForFunction(() => [...document.querySelectorAll('.info-key')].map((e) => e.textContent).join() === 'Cm,Dm', null, { timeout: 5000 })
  await shot('09d-key-corrected')
  await page.getByRole('button', { name: /^(Usar o tom detectado|Use the detected key)/ }).click()
  await page.getByRole('button', { name: /^(Usar o tom detectado|Use the detected key)/ }).waitFor({ state: 'detached' })

  step('setlist: create, add the song twice, auto-advance')
  await page.getByRole('button', { name: /^(Setlists)$/ }).click()
  await page.getByRole('button', { name: /^\+ (Novo setlist|New setlist)$/ }).click()
  const title = page.getByRole('textbox', { name: /^(Nome do setlist|Setlist name)$/ })
  await title.fill('Show de teste')
  await title.press('Enter')
  for (let i = 0; i < 2; i++) {
    await page.getByRole('button', { name: /^\+ (Adicionar músicas|Add songs)$/ }).click()
    const dialog = page.getByRole('dialog')
    await dialog.locator('label.pick').first().click()
    await dialog.getByRole('button', { name: /^(Adicionar|Add) 1/ }).click()
    await page.locator('.setlist-item').nth(i).waitFor()
  }
  // The radio reflects the saved value, so it flips after the server confirms the change.
  const auto = page.getByRole('radio', { name: /^(Seguir automaticamente|Continue automatically)$/ })
  await auto.click()
  await page.waitForFunction(() => document.querySelectorAll('input[name="between"]')[1]?.checked, null, { timeout: 5000 })

  step('prepare for the show')
  await page.getByRole('button', { name: /^(Preparar para o show|Prepare for the show)$/ }).click()
  await page.getByText(/^✓ (Tudo pronto para o show!|All set for the show!)/).waitFor({ timeout: 10 * 60_000 })
  const loud = await page.locator('.item-status .tiny').first().textContent()
  if (!/→\s*-?1[34][,.]\d LUFS/.test(loud.replace('−', '-'))) throw new Error(`unexpected loudness label: ${loud}`)
  console.log(`  loudness: ${loud}`)
  await shot('10-setlist-ready')

  step('show mode: play, confirm before skipping, confirm before leaving')
  await page.getByRole('button', { name: /^▶ (Tocar o show|Play the show)$/ }).click()
  await page.locator('.live').waitFor()
  await page.keyboard.press('Space')
  await waitLivePosition(1)
  await shot('11-live')
  await page.keyboard.press('ArrowRight')
  await page.getByRole('dialog').waitFor()
  await shot('12-live-confirm')
  await page.getByRole('dialog').getByRole('button', { name: /^(Cancelar|Cancel)$/ }).click()
  const before = await livePosition()
  await page.waitForTimeout(800)
  if ((await livePosition()) <= before) throw new Error('cancelling the confirmation stopped the music')
  await page.keyboard.press('Escape')
  await page.getByRole('dialog').getByRole('button', { name: /^(Sim, sair|Yes, leave)$/ }).click()
  await page.locator('.live').waitFor({ state: 'detached' })

  step('stems: separate the instruments, mix them, play the show with the live mixer, export')
  await page.getByRole('button', { name: /^(Músicas|Songs)$/ }).click()
  await page.locator('.song-row').first().click()
  await page.getByRole('tab', { name: /^(Voz|Vocals)$/ }).click()
  await page.getByText(/^(Separar os instrumentos|Separate the instruments)$/).click()
  const stemsReady = page.getByText(/Pronto! Ajuste o volume|Done! Set each part/)
  if (!(await stemsReady.isVisible())) {
    await page.getByRole('button', { name: /^(Separar instrumentos|Separate instruments)$/ }).click()
    const consent = page.getByRole('dialog')
    if (await consent.waitFor({ state: 'visible', timeout: 5000 }).then(() => true, () => false)) {
      await consent.getByRole('button', { name: /^(Baixar|Download)/ }).click()
    }
    const failed = page.locator('.error-box')
    await Promise.race([
      stemsReady.waitFor({ timeout: 15 * 60_000 }),
      failed.waitFor({ timeout: 15 * 60_000 }).then(async () => {
        throw new Error(`stem separation failed: ${await failed.innerText()}`)
      })
    ])
  }
  await page.getByRole('slider', { name: /^Volume: (Baixo|Bass)$/ }).fill('60')
  await page.getByRole('button', { name: /^(Silenciar|Mute)$/ }).nth(1).click() // drums
  await page.getByRole('button', { name: /^(Tocar|Play)$/ }).click()
  await page.waitForFunction(() => /^0:0[1-9]/.test(document.querySelector('.transport .lcd')?.textContent ?? ''), null, { timeout: 60_000 })
  await shot('17-stems-mixer')
  await page.getByRole('button', { name: /^(Pausar|Pause)$/ }).click()
  await page.waitForTimeout(800) // volumes are saved shortly after the last change
  const saved = await api('GET', '/songs')
  const volumes = saved.find((x) => x.separation_mode === 'stems')?.stem_volumes
  if (volumes?.drums !== 0 || volumes?.bass !== 0.6) throw new Error(`stem volumes not saved: ${JSON.stringify(volumes)}`)

  await page.getByRole('button', { name: /^(Setlists)$/ }).click()
  await page.locator('.song-row', { hasText: 'Show de teste' }).click()
  await page.getByRole('button', { name: /^(Preparar para o show|Prepare for the show)$/ }).click()
  await page.getByText(/^✓ (Tudo pronto para o show!|All set for the show!)/).waitFor({ timeout: 15 * 60_000 })
  await page.getByRole('button', { name: /^▶ (Tocar o show|Play the show)$/ }).click()
  await page.locator('.live-mixer').waitFor()
  await page.keyboard.press('Space')
  await waitLivePosition(1)
  const vocals = page.getByRole('slider', { name: /^Volume: (Voz|Vocals)$/ })
  await vocals.fill('50')
  await shot('18-live-mixer')
  // Double-click a fader: back to 100%.
  await vocals.dblclick()
  if (Number(await vocals.inputValue()) !== 100) throw new Error(`double-click: ${await vocals.inputValue()} != 100`)
  await page.keyboard.press('Space')
  await page.keyboard.press('Escape')
  await page.locator('.live').waitFor({ state: 'detached' })

  const setlist = (await api('GET', '/setlists')).find((x) => x.name === 'Show de teste')
  const exportDir = join(work, 'export')
  mkdirSync(exportDir, { recursive: true })
  const { job_id } = await api('POST', `/setlists/${setlist.id}/export`, { dest_dir: exportDir, stems: true, stem_labels: { drums: 'Bateria', bass: 'Baixo' } })
  let job
  for (let i = 0; i < 600 && !['done', 'failed'].includes(job?.status); i++) {
    await page.waitForTimeout(500)
    job = (await api('GET', '/jobs')).find((j) => j.id === job_id)
  }
  if (job?.status !== 'done') throw new Error(`stems export: ${JSON.stringify(job)}`)
  const stemFiles = job.result.files.filter((f) => f.includes('/'))
  if (!stemFiles.some((f) => f.endsWith(' - Baixo.wav')) || stemFiles.some((f) => f.endsWith(' - Bateria.wav'))) {
    throw new Error(`unexpected stem files: ${stemFiles.join(', ')}`)
  }
  console.log(`  exported ${job.result.files.length} files (${stemFiles.length} stems)`)

  step('YouTube link (fake downloader): rights notice, download, new song')
  await page.getByRole('button', { name: /^(Músicas|Songs)$/ }).click()
  await page.getByRole('textbox', { name: /^(Link do YouTube|YouTube link)$/ }).fill('https://youtu.be/dQw4w9WgXcQ')
  await page.getByRole('button', { name: /^(Baixar|Download)$/ }).click()
  const rights = page.getByRole('dialog')
  await rights.waitFor()
  await shot('13-youtube-rights')
  await rights.getByRole('button', { name: /^(Entendi, baixar|I understand, download)$/ }).click()
  await page.locator('.song-row', { hasText: 'Minha Canção' }).waitFor({ timeout: 60_000 })
  await page.locator('.song-row', { hasText: 'Minha Canção' }).click()
  await page.getByText('Banda Exemplo').first().waitFor()

  step('system: storage, downloader, updates, diagnostics')
  await page.getByRole('button', { name: /^(Sistema|System)$/ }).click()
  await page.getByText(/2099\.01\.01/).waitFor()
  await page.getByRole('button', { name: /^(Copiar informações de diagnóstico|Copy diagnostic info)$/ }).click()
  await page.getByText(/^✓ (Copiado|Copied)$/).waitFor()
  await shot('14-system')

  step('models and tasks')
  await page.getByRole('button', { name: /^(Modelos de IA|AI models)$/ }).click()
  await page.locator('.model-card').first().waitFor()
  await shot('15-models')
  await page.locator('.jobs-button').click()
  await page.locator('.jobs-panel').waitFor()
  await shot('16-jobs')
  console.log('✓ smoke test passed')
} catch (err) {
  await shot('error').catch(() => {})
  console.error('✗ smoke test failed:', err)
  process.exitCode = 1
} finally {
  await app.close()
}
