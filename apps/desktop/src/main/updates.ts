import { app, BrowserWindow, shell } from 'electron'
import { autoUpdater } from 'electron-updater'
import { log } from './logger'
import { RELEASES_URL, canOfferRestart, isNewer, updateMode, type UpdateMode, type UpdateState } from './update-policy'

const FIRST_CHECK_DELAY_MS = 15_000
const CHECK_EVERY_MS = 6 * 60 * 60 * 1000

/** App updates from GitHub Releases (electron-updater). See update-policy.ts for the rules. */
export class Updates {
  private state: UpdateState = { status: 'idle' }
  private mode: UpdateMode
  private showMode = false
  private timer: NodeJS.Timeout | null = null

  constructor(private readonly window: () => BrowserWindow | null) {
    // Signed macOS builds would set SET_PRONTO_SIGNED at build time (see electron-builder config).
    this.mode = updateMode(app.isPackaged, process.platform, process.env.SET_PRONTO_SIGNED === '1')
    if (this.mode === 'off') this.state = { status: 'disabled' }
  }

  start(): void {
    if (this.mode === 'off') return
    autoUpdater.logger = { info: (m) => log.info(String(m)), warn: (m) => log.warn(String(m)), error: (m) => log.error(String(m)), debug: () => {} }
    autoUpdater.autoDownload = this.mode === 'install'
    autoUpdater.autoInstallOnAppQuit = false // only when the user chooses to restart
    autoUpdater.on('checking-for-update', () => this.set({ status: 'checking' }))
    autoUpdater.on('update-not-available', () => this.set({ status: 'none' }))
    autoUpdater.on('update-available', (info) => {
      if (!isNewer(app.getVersion(), info.version)) {
        log.warn(`Ignoring update ${info.version}: not newer than ${app.getVersion()}`)
        this.set({ status: 'none' })
        return
      }
      this.set({ status: 'available', version: info.version, mode: this.mode, url: RELEASES_URL })
    })
    autoUpdater.on('download-progress', (p) => {
      const version = 'version' in this.state ? this.state.version : ''
      this.set({ status: 'downloading', version, percent: Math.round(p.percent) })
    })
    autoUpdater.on('update-downloaded', (info) => this.set({ status: 'ready', version: info.version }))
    autoUpdater.on('error', (err) => {
      log.warn('Update check failed', String(err))
      this.set({ status: 'error', message: String(err?.message ?? err) })
    })
    setTimeout(() => void this.check(), FIRST_CHECK_DELAY_MS)
    this.timer = setInterval(() => void this.check(), CHECK_EVERY_MS)
  }

  async check(): Promise<void> {
    if (this.mode === 'off') {
      this.set({ status: 'disabled' })
      return
    }
    if (this.state.status === 'downloading' || this.state.status === 'ready') return
    try {
      await autoUpdater.checkForUpdates()
    } catch (err) {
      this.set({ status: 'error', message: String(err) })
    }
  }

  install(): void {
    if (!canOfferRestart(this.state, this.showMode)) return
    log.info('Restarting to install update')
    autoUpdater.quitAndInstall(false, true)
  }

  openReleasePage(): void {
    void shell.openExternal(RELEASES_URL)
  }

  setShowMode(active: boolean): void {
    this.showMode = active
    this.broadcast()
  }

  getState(): UpdateState & { canRestart: boolean } {
    return { ...this.state, canRestart: canOfferRestart(this.state, this.showMode) }
  }

  stop(): void {
    if (this.timer) clearInterval(this.timer)
  }

  private set(state: UpdateState): void {
    this.state = state
    this.broadcast()
  }

  private broadcast(): void {
    this.window()?.webContents.send('updates:state', this.getState())
  }
}
