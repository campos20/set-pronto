// Download the external binaries bundled with the app (ffmpeg, ffprobe, yt-dlp, rubberband) into resources/bin.
// Rubber Band has no official Linux build: on Linux run scripts/build-rubberband-linux.sh instead.
// Every download is verified against a SHA-256 pinned below. To bump a version, update the URL and
// hash together (and keep the 14-day minimum release age rule from AGENTS.md).
//
// Usage: node scripts/fetch-binaries.mjs [--platform darwin|linux|win32] [--arch arm64|x64]

import { execFileSync } from 'node:child_process'
import { createHash } from 'node:crypto'
import { chmodSync, copyFileSync, existsSync, mkdirSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { dirname, join, resolve } from 'node:path'
import { fileURLToPath } from 'node:url'
import { parseArgs } from 'node:util'
import { gunzipSync } from 'node:zlib'

const FFMPEG = 'https://github.com/eugeneware/ffmpeg-static/releases/download/b6.1.1'
const YTDLP = 'https://github.com/yt-dlp/yt-dlp/releases/download/2026.10.26'
const RUBBERBAND = 'https://breakfastquay.com/files/releases'

// Official Rubber Band 4.0.0 command-line builds (GPL-2.0-or-later; run as a separate process).
// The macOS build is universal (arm64 + x86_64). Archive members are listed as {dest: path in archive}.
const RUBBERBAND_MAC = {
  name: 'rubberband', url: `${RUBBERBAND}/rubberband-4.0.0-gpl-executable-macos.tar.bz2`,
  sha256: '0dc91509a31a94c1144436cc20e6f1d165bdab39fe125f9be7d46139921b733f',
  archive: { rubberband: 'rubberband-4.0.0-gpl-executable-macos/rubberband' }
}
const RUBBERBAND_WIN = {
  name: 'rubberband.exe', url: `${RUBBERBAND}/rubberband-4.0.0-gpl-executable-windows.zip`,
  sha256: 'f2d47fc64dbb42f6cc62edf7933ac4fa89d8f0ef8b9cf97b6afc263a7fe05644',
  archive: {
    'rubberband.exe': 'rubberband-4.0.0-gpl-executable-windows/rubberband.exe',
    'sndfile.dll': 'rubberband-4.0.0-gpl-executable-windows/sndfile.dll'
  }
}

/** target → list of { name, url, sha256 (of the downloaded file), gzip } */
const MANIFEST = {
  'darwin-arm64': [
    { name: 'ffmpeg', url: `${FFMPEG}/ffmpeg-darwin-arm64.gz`, gzip: true,
      sha256: '8923876afa8db5585022d7860ec7e589af192f441c56793971276d450ed3bbfa' },
    { name: 'ffprobe', url: `${FFMPEG}/ffprobe-darwin-arm64.gz`, gzip: true,
      sha256: 'd986a8ec7b030899fe66a8a288ed809a3543338705a3ce178cfb85869c5d80be' },
    { name: 'yt-dlp', url: `${YTDLP}/yt-dlp_macos`,
      sha256: '0f922c15ccc0b83eefa1c8bc9104e434318c4bf16e408e1ee93b7745a6efe0aa' },
    RUBBERBAND_MAC
  ],
  'darwin-x64': [
    { name: 'ffmpeg', url: `${FFMPEG}/ffmpeg-darwin-x64.gz`, gzip: true,
      sha256: '929b375c1182d956c51f7ac25e0b2b0411fb01f6f407aa15c9758efeb4242106' },
    { name: 'ffprobe', url: `${FFMPEG}/ffprobe-darwin-x64.gz`, gzip: true,
      sha256: 'd4da574d6e2e197bd259b47d69cf262df9e312af24ad960444f6d806d3d4c186' },
    { name: 'yt-dlp', url: `${YTDLP}/yt-dlp_macos`,
      sha256: '0f922c15ccc0b83eefa1c8bc9104e434318c4bf16e408e1ee93b7745a6efe0aa' },
    RUBBERBAND_MAC
  ],
  'linux-x64': [
    { name: 'ffmpeg', url: `${FFMPEG}/ffmpeg-linux-x64.gz`, gzip: true,
      sha256: 'bfe8a8fc511530457b528c48d77b5737527b504a3797a9bc4866aeca69c2dffa' },
    { name: 'ffprobe', url: `${FFMPEG}/ffprobe-linux-x64.gz`, gzip: true,
      sha256: '25d9b6ccb05e3d9de9e04e31e2506d8dd7f9f0418981965ac6df12e8d3afd067' },
    { name: 'yt-dlp', url: `${YTDLP}/yt-dlp_linux`,
      sha256: '767ba9dce7052aa196f8b12652f433d76de128ba168966fa84b6394d5e6c6795' }
  ],
  'win32-x64': [
    { name: 'ffmpeg.exe', url: `${FFMPEG}/ffmpeg-win32-x64.gz`, gzip: true,
      sha256: '8883a3dffbd0a16cf4ef95206ea05283f78908dbfb118f73c83f4951dcc06d77' },
    { name: 'ffprobe.exe', url: `${FFMPEG}/ffprobe-win32-x64.gz`, gzip: true,
      sha256: 'f309e6223ad89d2fe54bccd420a7709b66fd27540674e92309578ed491a43c8d' },
    { name: 'yt-dlp.exe', url: `${YTDLP}/yt-dlp.exe`,
      sha256: 'f5389d3698ecde4ef06f4e6b1ce0294fe9ac1396228c8990b8d3416d6d177a7d' },
    RUBBERBAND_WIN
  ]
}

const { values } = parseArgs({
  options: { platform: { type: 'string' }, arch: { type: 'string' } }
})
const target = `${values.platform ?? process.platform}-${values.arch ?? process.arch}`
const entries = MANIFEST[target]
if (!entries) {
  console.error(`No binaries configured for ${target}. Supported: ${Object.keys(MANIFEST).join(', ')}`)
  process.exit(1)
}

const here = dirname(fileURLToPath(import.meta.url))
const outDir = resolve(here, '..', 'resources', 'bin')
const stampFile = join(outDir, '.manifest.json')
mkdirSync(outDir, { recursive: true })

const sha256 = (buf) => createHash('sha256').update(buf).digest('hex')

/** GET with retries: GitHub's release CDN occasionally answers with transient errors. */
async function download(url, attempts = 5) {
  for (let i = 1; ; i++) {
    try {
      const res = await fetch(url)
      if (!res.ok) throw new Error(`HTTP ${res.status}`)
      return Buffer.from(await res.arrayBuffer())
    } catch (err) {
      if (i >= attempts) throw new Error(`Download failed after ${attempts} attempts (${err.message}): ${url}`)
      process.stdout.write(`(retry ${i}: ${err.message}) `)
      await new Promise((r) => setTimeout(r, 5000 * i))
    }
  }
}
const stamps = existsSync(stampFile) ? JSON.parse(readFileSync(stampFile, 'utf8')) : {}

for (const entry of entries) {
  const dest = join(outDir, entry.name)
  if (existsSync(dest) && stamps[entry.name] === entry.sha256) {
    console.log(`✓ ${entry.name} (cached)`)
    continue
  }
  process.stdout.write(`↓ ${entry.name} … `)
  const data = await download(entry.url)
  const actual = sha256(data)
  if (actual !== entry.sha256) {
    throw new Error(`Checksum mismatch for ${entry.url}\n  expected ${entry.sha256}\n  actual   ${actual}`)
  }
  if (entry.archive) {
    // bsdtar (macOS, Windows) reads both .tar.bz2 and .zip.
    const tmp = mkdtempSync(join(tmpdir(), 'set-pronto-bin-'))
    try {
      const file = join(tmp, entry.url.split('/').pop())
      writeFileSync(file, data)
      execFileSync('tar', ['-xf', file, '-C', tmp])
      for (const [name, member] of Object.entries(entry.archive)) {
        copyFileSync(join(tmp, member), join(outDir, name))
        chmodSync(join(outDir, name), 0o755)
      }
    } finally {
      rmSync(tmp, { recursive: true, force: true })
    }
  } else {
    writeFileSync(dest, entry.gzip ? gunzipSync(data) : data)
    chmodSync(dest, 0o755)
  }
  stamps[entry.name] = entry.sha256
  console.log('ok')
}

// Remove binaries from another target (e.g. after switching arch) from the stamp file.
const keep = Object.fromEntries(entries.map((e) => [e.name, stamps[e.name]]))
writeFileSync(stampFile, JSON.stringify(keep, null, 2))
console.log(`Binaries for ${target} in ${outDir}`)
if (target.startsWith('linux') && !existsSync(join(outDir, 'rubberband'))) {
  console.log('Note: Rubber Band is not downloaded on Linux. Build it with scripts/build-rubberband-linux.sh')
}
