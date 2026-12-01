import { BrowserWindow, Notification, powerSaveBlocker } from 'electron'
import type { BackendState } from '../shared/types'
import { JobTracker, type BatchSummary, type JobSnapshot } from './job-tracker'
import { log } from './logger'

type Connection = { baseUrl: string; token: string }

/**
 * Follows the backend's job events (SSE) so the computer stays awake while work is running and a
 * notification appears when a batch finishes. Independent of the renderer, so it works with the
 * window closed or minimized.
 */
export class JobWatcher {
  private tracker = new JobTracker()
  private blockerId: number | null = null
  private abort: AbortController | null = null
  private conn: Connection | null = null
  private language: 'pt-BR' | 'en' = 'pt-BR'

  setLanguage(lang: string): void {
    this.language = lang === 'en' ? 'en' : 'pt-BR'
  }

  onBackendState(state: BackendState): void {
    if (state.status === 'ready') {
      if (this.conn?.baseUrl === state.baseUrl) return
      this.conn = { baseUrl: state.baseUrl, token: state.token }
      void this.follow()
    } else {
      this.stop()
    }
  }

  stop(): void {
    this.abort?.abort()
    this.abort = null
    this.conn = null
    this.tracker.reset([])
    this.syncPower()
  }

  private async follow(): Promise<void> {
    this.abort?.abort()
    const abort = new AbortController()
    this.abort = abort
    let delay = 1000
    while (!abort.signal.aborted && this.conn) {
      const conn = this.conn
      try {
        const headers = { 'X-Set-Pronto-Token': conn.token }
        const jobs = (await (await fetch(`${conn.baseUrl}/jobs`, { headers, signal: abort.signal })).json()) as JobSnapshot[]
        this.tracker.reset(jobs)
        this.syncPower()
        const res = await fetch(`${conn.baseUrl}/events`, { headers, signal: abort.signal })
        if (!res.ok || !res.body) throw new Error(`events: HTTP ${res.status}`)
        delay = 1000
        await this.read(res.body)
      } catch (err) {
        if (abort.signal.aborted) return
        log.warn('Job event stream interrupted; reconnecting', String(err))
      }
      await new Promise((r) => setTimeout(r, delay))
      delay = Math.min(delay * 2, 15_000)
    }
  }

  private async read(body: ReadableStream<Uint8Array>): Promise<void> {
    const decoder = new TextDecoder()
    let buffer = ''
    for await (const chunk of body as unknown as AsyncIterable<Uint8Array>) {
      buffer += decoder.decode(chunk, { stream: true })
      let idx: number
      while ((idx = buffer.indexOf('\n\n')) >= 0) {
        const frame = buffer.slice(0, idx)
        buffer = buffer.slice(idx + 2)
        const data = frame
          .split('\n')
          .filter((l) => l.startsWith('data: '))
          .map((l) => l.slice(6))
          .join('\n')
        if (data) this.handle(data)
      }
    }
  }

  private handle(data: string): void {
    let event: { type?: string; job?: JobSnapshot }
    try {
      event = JSON.parse(data)
    } catch {
      return
    }
    if (event.type !== 'job' || !event.job) return
    const summary = this.tracker.update(event.job)
    this.syncPower()
    if (summary) this.notify(summary)
  }

  private syncPower(): void {
    const want = this.tracker.keepAwake
    if (want && this.blockerId === null) {
      this.blockerId = powerSaveBlocker.start('prevent-app-suspension')
      log.info('Keeping the computer awake while jobs run')
    } else if (!want && this.blockerId !== null) {
      powerSaveBlocker.stop(this.blockerId)
      this.blockerId = null
      log.info('Jobs finished; computer may sleep again')
    }
  }

  private notify(summary: BatchSummary): void {
    const focused = BrowserWindow.getFocusedWindow() !== null
    if (focused || !Notification.isSupported()) return
    const pt = this.language === 'pt-BR'
    const title = summary.failed === 0 ? (pt ? 'Tudo pronto!' : 'All done!') : pt ? 'Terminado, com problemas' : 'Finished with problems'
    const body = pt
      ? `${summary.done} concluído(s)${summary.failed ? `, ${summary.failed} com erro` : ''}.`
      : `${summary.done} finished${summary.failed ? `, ${summary.failed} failed` : ''}.`
    new Notification({ title, body }).show()
  }
}
