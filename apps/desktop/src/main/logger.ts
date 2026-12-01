import { app } from 'electron'
import { appendFileSync, mkdirSync, renameSync, statSync } from 'node:fs'
import { join } from 'node:path'

const MAX_BYTES = 5 * 1024 * 1024

export function logDir(): string {
  return app.getPath('logs')
}

function logFile(): string {
  return join(logDir(), 'main.log')
}

function rotateIfNeeded(file: string): void {
  try {
    if (statSync(file).size > MAX_BYTES) renameSync(file, `${file}.1`)
  } catch {
    // file does not exist yet
  }
}

function write(level: string, message: string, extra?: unknown): void {
  const suffix = extra === undefined ? '' : ` ${extra instanceof Error ? extra.stack : JSON.stringify(extra)}`
  const line = `${new Date().toISOString()} ${level} [main] ${message}${suffix}\n`
  if (!app.isPackaged) process.stdout.write(line)
  try {
    mkdirSync(logDir(), { recursive: true })
    const file = logFile()
    rotateIfNeeded(file)
    appendFileSync(file, line)
  } catch {
    // never let logging crash the app
  }
}

export const log = {
  info: (msg: string, extra?: unknown) => write('INFO', msg, extra),
  warn: (msg: string, extra?: unknown) => write('WARN', msg, extra),
  error: (msg: string, extra?: unknown) => write('ERROR', msg, extra),
  /** Raw passthrough for sidecar stderr (already formatted by Python's logging). */
  raw: (text: string) => write('BACKEND', text.trimEnd())
}
