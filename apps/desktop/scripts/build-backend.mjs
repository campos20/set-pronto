// Freeze the Python backend with PyInstaller and copy it to resources/backend, then smoke-test it.
import { execFileSync } from 'node:child_process'
import { cpSync, lstatSync, readdirSync, rmSync } from 'node:fs'
import { dirname, join, resolve } from 'node:path'
import { fileURLToPath } from 'node:url'

const here = dirname(fileURLToPath(import.meta.url))
const backendDir = resolve(here, '../../../backend')
const specDir = join(backendDir, 'pyinstaller')
const distDir = join(backendDir, 'build', 'dist')
const workDir = join(backendDir, 'build', 'work')
const outDir = resolve(here, '..', 'resources', 'backend')

const run = (file, args, opts = {}) => execFileSync(file, args, { stdio: 'inherit', ...opts })

run('uv', ['sync', '--frozen', '--project', backendDir])
run(
  'uv',
  ['run', '--project', backendDir, 'pyinstaller', 'backend.spec', '--noconfirm', '--clean',
    '--distpath', distDir, '--workpath', workDir],
  { cwd: specDir }
)

rmSync(outDir, { recursive: true, force: true })
cpSync(join(distDir, 'set-pronto-backend'), outDir, { recursive: true, verbatimSymlinks: true })

function dirSize(p) {
  const s = lstatSync(p) // do not follow PyInstaller's symlinks (double counting)
  if (!s.isDirectory()) return s.size
  return readdirSync(p).reduce((sum, name) => sum + dirSize(join(p, name)), 0)
}
console.log(`Backend copied to ${outDir} (${(dirSize(outDir) / 1024 / 1024).toFixed(0)} MB)`)

// Smoke test: the frozen binary must start and import torch.
const exe = join(outDir, process.platform === 'win32' ? 'set-pronto-backend.exe' : 'set-pronto-backend')
const t0 = Date.now()
const out = execFileSync(exe, ['device'], { encoding: 'utf8' }).trim().split(/\r?\n/).pop()
console.log(`Smoke test (${Date.now() - t0} ms): ${out}`)
const info = JSON.parse(out)
if (!info.torch_version) {
  console.error('torch failed to load in the frozen backend')
  process.exit(1)
}

// The whole separation stack must import (catches modules PyInstaller missed).
try {
  const self = execFileSync(exe, ['selftest'], { encoding: 'utf8' }).trim().split(/\r?\n/).pop()
  console.log(`Selftest: ${self}`)
} catch (err) {
  console.error(`Selftest failed:\n${err.stdout ?? err}`)
  process.exit(1)
}
