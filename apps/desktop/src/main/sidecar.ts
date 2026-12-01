import { app } from 'electron'
import { spawn, type ChildProcessWithoutNullStreams } from 'node:child_process'
import { randomBytes } from 'node:crypto'
import { EventEmitter } from 'node:events'
import { existsSync } from 'node:fs'
import { delimiter, join, resolve } from 'node:path'
import type { BackendState } from '../shared/types'
import { log, logDir } from './logger'
import { nextRestartDelay, parseReadyLine, splitLines } from './sidecar-protocol'

const READY_TIMEOUT_MS = 90_000 // first launch of a frozen backend can be slow (Gatekeeper scan)
const HEALTH_TIMEOUT_MS = 15_000
const STOP_GRACE_MS = 3_000

type Command = { file: string; args: string[]; cwd?: string }

function backendCommand(): Command {
  const exe = process.platform === 'win32' ? 'set-pronto-backend.exe' : 'set-pronto-backend'
  if (app.isPackaged) {
    return { file: join(process.resourcesPath, 'backend', exe), args: ['serve', '--watch-stdin'] }
  }
  // Development: run from source with the backend's virtualenv (created by `uv sync`).
  const backendDir = resolve(app.getAppPath(), '..', '..', 'backend')
  const venvPython =
    process.platform === 'win32'
      ? join(backendDir, '.venv', 'Scripts', 'python.exe')
      : join(backendDir, '.venv', 'bin', 'python')
  if (existsSync(venvPython)) {
    return { file: venvPython, args: ['-m', 'set_pronto.cli', 'serve', '--watch-stdin'], cwd: backendDir }
  }
  return {
    file: 'uv',
    args: ['run', '--project', backendDir, 'set-pronto-backend', 'serve', '--watch-stdin'],
    cwd: backendDir
  }
}

function binDir(): string {
  return app.isPackaged
    ? join(process.resourcesPath, 'bin')
    : resolve(app.getAppPath(), 'resources', 'bin')
}

export class Sidecar extends EventEmitter {
  private child: ChildProcessWithoutNullStreams | null = null
  private readonly token = randomBytes(32).toString('base64url')
  private state: BackendState = { status: 'starting' }
  private crashTimes: number[] = []
  private stopping = false

  getState(): BackendState {
    return this.state
  }

  private setState(state: BackendState): void {
    this.state = state
    this.emit('state', state)
  }

  start(): void {
    this.stopping = false
    this.setState({ status: 'starting' })
    const cmd = backendCommand()
    log.info(`Starting backend: ${cmd.file} ${cmd.args.join(' ')}`)

    const env = {
      ...process.env,
      SET_PRONTO_TOKEN: this.token,
      SET_PRONTO_LOG_DIR: logDir(),
      // An explicit value (tests, development) wins over the default location.
      SET_PRONTO_LIBRARY_DIR: process.env.SET_PRONTO_LIBRARY_DIR ?? join(app.getPath('userData'), 'library'),
      SET_PRONTO_BIN_DIR: binDir(),
      PATH: [binDir(), process.env.PATH ?? ''].join(delimiter),
      PYTHONUNBUFFERED: '1'
    }
    const child = spawn(cmd.file, cmd.args, { cwd: cmd.cwd, env, windowsHide: true })
    this.child = child

    let buffer = ''
    let ready = false
    const readyTimer = setTimeout(() => {
      if (!ready) this.fail('backend_timeout', 'Backend did not become ready in time')
    }, READY_TIMEOUT_MS)

    child.stdout.setEncoding('utf8')
    child.stdout.on('data', (chunk: string) => {
      const { lines, rest } = splitLines(buffer + chunk)
      buffer = rest
      for (const line of lines) {
        const event = parseReadyLine(line)
        if (event && !ready) {
          ready = true
          clearTimeout(readyTimer)
          void this.waitForHealth(event.port)
        }
      }
    })
    child.stderr.setEncoding('utf8')
    child.stderr.on('data', (chunk: string) => log.raw(chunk))

    child.on('error', (err) => {
      clearTimeout(readyTimer)
      log.error('Failed to spawn backend', err)
      this.fail('backend_spawn_failed', err.message)
    })
    child.on('exit', (code, signal) => {
      clearTimeout(readyTimer)
      if (this.child !== child) return // a previous process exiting after a restart
      this.child = null
      if (this.stopping) return
      log.warn(`Backend exited unexpectedly (code=${code}, signal=${signal})`)
      this.handleCrash()
    })
  }

  private async waitForHealth(port: number): Promise<void> {
    const baseUrl = `http://127.0.0.1:${port}`
    const deadline = Date.now() + HEALTH_TIMEOUT_MS
    while (Date.now() < deadline && !this.stopping) {
      try {
        const res = await fetch(`${baseUrl}/health`)
        if (res.ok) {
          log.info(`Backend ready at ${baseUrl}`)
          this.setState({ status: 'ready', baseUrl, token: this.token })
          return
        }
      } catch {
        // not accepting connections yet
      }
      await new Promise((r) => setTimeout(r, 200))
    }
    this.fail('backend_unhealthy', 'Backend health check failed')
  }

  private handleCrash(): void {
    const now = Date.now()
    this.crashTimes.push(now)
    const delay = nextRestartDelay(this.crashTimes, now)
    if (delay === null) {
      this.setState({ status: 'error', errorCode: 'backend_crashed' })
      return
    }
    this.setState({ status: 'starting' })
    setTimeout(() => this.start(), delay)
  }

  private fail(errorCode: string, detail: string): void {
    log.error(`Backend error: ${errorCode}: ${detail}`)
    this.stopping = true
    this.kill()
    this.setState({ status: 'error', errorCode })
  }

  /** Manual retry from the UI after an error. */
  restart(): void {
    this.stop()
    this.crashTimes = []
    this.start()
  }

  private kill(): void {
    const child = this.child
    if (!child) return
    // Closing stdin makes the backend exit on its own (--watch-stdin); force-kill as a fallback.
    child.stdin.end()
    const timer = setTimeout(() => child.kill('SIGKILL'), STOP_GRACE_MS)
    child.once('exit', () => clearTimeout(timer))
  }

  stop(): void {
    this.stopping = true
    this.kill()
  }
}
