// Download the external binaries bundled with the app (ffmpeg, ffprobe, yt-dlp) into resources/bin.
// Every download is verified against a SHA-256 pinned below. To bump a version, update the URL and
// hash together (and keep the 14-day minimum release age rule from AGENTS.md).
//
// Usage: node scripts/fetch-binaries.mjs [--platform darwin|linux|win32] [--arch arm64|x64]

import { createHash } from 'node:crypto'
import { chmodSync, existsSync, mkdirSync, readFileSync, writeFileSync } from 'node:fs'
import { dirname, join, resolve } from 'node:path'
import { fileURLToPath } from 'node:url'
import { parseArgs } from 'node:util'
import { gunzipSync } from 'node:zlib'

const FFMPEG = 'https://github.com/eugeneware/ffmpeg-static/releases/download/b6.1.1'
const YTDLP = 'https://github.com/yt-dlp/yt-dlp/releases/download/2026.10.26'

/** target → list of { name, url, sha256 (of the downloaded file), gzip } */
const MANIFEST = {
  'darwin-arm64': [
    { name: 'ffmpeg', url: `${FFMPEG}/ffmpeg-darwin-arm64.gz`, gzip: true,
      sha256: '8923876afa8db5585022d7860ec7e589af192f441c56793971276d450ed3bbfa' },
    { name: 'ffprobe', url: `${FFMPEG}/ffprobe-darwin-arm64.gz`, gzip: true,
      sha256: 'd986a8ec7b030899fe66a8a288ed809a3543338705a3ce178cfb85869c5d80be' },
    { name: 'yt-dlp', url: `${YTDLP}/yt-dlp_macos`,
      sha256: '0f922c15ccc0b83eefa1c8bc9104e434318c4bf16e408e1ee93b7745a6efe0aa' }
  ],
  'darwin-x64': [
    { name: 'ffmpeg', url: `${FFMPEG}/ffmpeg-darwin-x64.gz`, gzip: true,
      sha256: '929b375c1182d956c51f7ac25e0b2b0411fb01f6f407aa15c9758efeb4242106' },
    { name: 'ffprobe', url: `${FFMPEG}/ffprobe-darwin-x64.gz`, gzip: true,
      sha256: 'd4da574d6e2e197bd259b47d69cf262df9e312af24ad960444f6d806d3d4c186' },
    { name: 'yt-dlp', url: `${YTDLP}/yt-dlp_macos`,
      sha256: '0f922c15ccc0b83eefa1c8bc9104e434318c4bf16e408e1ee93b7745a6efe0aa' }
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
      sha256: 'f5389d3698ecde4ef06f4e6b1ce0294fe9ac1396228c8990b8d3416d6d177a7d' }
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
const stamps = existsSync(stampFile) ? JSON.parse(readFileSync(stampFile, 'utf8')) : {}

for (const entry of entries) {
  const dest = join(outDir, entry.name)
  if (existsSync(dest) && stamps[entry.name] === entry.sha256) {
    console.log(`✓ ${entry.name} (cached)`)
    continue
  }
  process.stdout.write(`↓ ${entry.name} … `)
  const res = await fetch(entry.url)
  if (!res.ok) throw new Error(`Download failed (${res.status}): ${entry.url}`)
  const data = Buffer.from(await res.arrayBuffer())
  const actual = sha256(data)
  if (actual !== entry.sha256) {
    throw new Error(`Checksum mismatch for ${entry.url}\n  expected ${entry.sha256}\n  actual   ${actual}`)
  }
  writeFileSync(dest, entry.gzip ? gunzipSync(data) : data)
  chmodSync(dest, 0o755)
  stamps[entry.name] = entry.sha256
  console.log('ok')
}

// Remove binaries from another target (e.g. after switching arch) from the stamp file.
const keep = Object.fromEntries(entries.map((e) => [e.name, stamps[e.name]]))
writeFileSync(stampFile, JSON.stringify(keep, null, 2))
console.log(`Binaries for ${target} in ${outDir}`)
