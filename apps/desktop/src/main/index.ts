import { app, BrowserWindow, clipboard, dialog, ipcMain, Menu, powerSaveBlocker, shell, type MenuItemConstructorOptions } from 'electron'
import { join } from 'node:path'
import type { AppInfo } from '../shared/types'
import { JobWatcher } from './job-watcher'
import { log, logDir } from './logger'
import { Sidecar } from './sidecar'
import { Updates } from './updates'

// Separate profile for tests/parallel dev runs; must happen before the single-instance lock.
if (process.env.SET_PRONTO_USER_DATA_DIR) app.setPath('userData', process.env.SET_PRONTO_USER_DATA_DIR)

const APP_NAME = 'Set Pronto'
app.setName(APP_NAME)

/** The app icon: bundled next to the app when packaged, from build/ in development. */
function iconPath(): string {
  return app.isPackaged ? join(process.resourcesPath, 'icon.png') : join(app.getAppPath(), 'build', 'icon.png')
}

const sidecar = new Sidecar()
const jobWatcher = new JobWatcher()

const AUDIO_EXTENSIONS = ['mp3', 'wav', 'flac', 'm4a', 'aac', 'ogg', 'aif', 'aiff']
let mainWindow: BrowserWindow | null = null
let showModeBlocker: number | null = null
const updates = new Updates(() => mainWindow)

function createWindow(): void {
  mainWindow = new BrowserWindow({
    width: 1200,
    height: 800,
    minWidth: 900,
    minHeight: 600,
    title: APP_NAME,
    icon: iconPath(), // Windows/Linux window and taskbar icon
    backgroundColor: '#111318',
    show: false,
    webPreferences: {
      preload: join(__dirname, '../preload/index.js'),
      contextIsolation: true,
      sandbox: true,
      nodeIntegration: false
    }
  })
  mainWindow.once('ready-to-show', () => mainWindow?.show())
  mainWindow.on('closed', () => (mainWindow = null))

  // Open external links in the browser, never inside the app.
  mainWindow.webContents.setWindowOpenHandler(({ url }) => {
    if (url.startsWith('https://')) void shell.openExternal(url)
    return { action: 'deny' }
  })
  mainWindow.webContents.on('will-navigate', (event) => event.preventDefault())

  if (!app.isPackaged && process.env.ELECTRON_RENDERER_URL) {
    void mainWindow.loadURL(process.env.ELECTRON_RENDERER_URL)
  } else {
    void mainWindow.loadFile(join(__dirname, '../renderer/index.html'))
  }
}

function openLogs(): void {
  void shell.openPath(logDir())
}

function buildMenu(): void {
  const isMac = process.platform === 'darwin'
  const template: MenuItemConstructorOptions[] = [
    ...(isMac ? [{ role: 'appMenu' as const }] : []),
    { role: 'fileMenu' },
    { role: 'editMenu' },
    { role: 'viewMenu' },
    { role: 'windowMenu' },
    {
      role: 'help',
      submenu: [
        { label: app.getLocale().startsWith('pt') ? 'Abrir logs' : 'Open logs', click: openLogs },
        {
          label: app.getLocale().startsWith('pt') ? 'Verificar atualizações' : 'Check for updates',
          click: () => void updates.check()
        }
      ]
    }
  ]
  Menu.setApplicationMenu(Menu.buildFromTemplate(template))
}

function registerIpc(): void {
  ipcMain.handle('backend:get-state', () => sidecar.getState())
  ipcMain.handle('backend:restart', () => sidecar.restart())
  ipcMain.handle('app:open-logs', () => openLogs())
  ipcMain.handle('app:open-library', () =>
    shell.openPath(process.env.SET_PRONTO_LIBRARY_DIR ?? join(app.getPath('userData'), 'library'))
  )
  ipcMain.on('app:set-language', (_, language: string) => jobWatcher.setLanguage(language))
  ipcMain.handle('dialog:pick-audio', async () => {
    const options: Electron.OpenDialogOptions = {
      properties: ['openFile', 'multiSelections'],
      filters: [{ name: 'Audio', extensions: AUDIO_EXTENSIONS }]
    }
    const result = mainWindow
      ? await dialog.showOpenDialog(mainWindow, options)
      : await dialog.showOpenDialog(options)
    return result.canceled ? [] : result.filePaths
  })
  ipcMain.handle('dialog:pick-folder', async () => {
    const options: Electron.OpenDialogOptions = { properties: ['openDirectory', 'createDirectory'] }
    const result = mainWindow ? await dialog.showOpenDialog(mainWindow, options) : await dialog.showOpenDialog(options)
    return result.canceled ? null : result.filePaths[0]
  })
  ipcMain.handle('app:show-in-folder', (_, path: string) => {
    if (typeof path === 'string' && path) shell.showItemInFolder(path)
  })
  ipcMain.handle('dialog:save-audio', async (_, name: string, extension: string, title: string) => {
    // The library also takes .opus, which the file picker does not offer.
    if (![...AUDIO_EXTENSIONS, 'opus'].includes(extension)) return null
    const safe = String(name ?? '').replace(/[\\/:*?"<>|]+/g, ' ').trim() || 'audio'
    const options: Electron.SaveDialogOptions = {
      title: String(title ?? ''),
      defaultPath: join(app.getPath('music'), `${safe}.${extension}`),
      filters: [{ name: extension.toUpperCase(), extensions: [extension] }],
      properties: ['createDirectory', 'showOverwriteConfirmation']
    }
    const result = mainWindow ? await dialog.showSaveDialog(mainWindow, options) : await dialog.showSaveDialog(options)
    if (result.canceled || !result.filePath) return null
    return result.filePath.toLowerCase().endsWith(`.${extension}`) ? result.filePath : `${result.filePath}.${extension}`
  })
  ipcMain.handle('dialog:save-musicxml', async (_, name: string, title: string) => {
    const safe = String(name ?? '').replace(/[\\/:*?"<>|]+/g, ' ').trim() || 'lead-sheet'
    const options: Electron.SaveDialogOptions = {
      title: String(title ?? ''),
      defaultPath: join(app.getPath('documents'), `${safe}.musicxml`),
      filters: [{ name: 'MusicXML', extensions: ['musicxml'] }],
      properties: ['createDirectory', 'showOverwriteConfirmation']
    }
    const result = mainWindow ? await dialog.showSaveDialog(mainWindow, options) : await dialog.showSaveDialog(options)
    if (result.canceled || !result.filePath) return null
    return result.filePath.toLowerCase().endsWith('.musicxml') ? result.filePath : `${result.filePath}.musicxml`
  })
  // Opens a lead sheet in the user's notation app (MuseScore...). Only .musicxml files: the
  // renderer must not be able to open arbitrary files or programs.
  ipcMain.handle('app:open-musicxml', async (_, path: string) => {
    if (typeof path !== 'string' || !path.toLowerCase().endsWith('.musicxml')) return false
    return (await shell.openPath(path)) === ''
  })
  // While the live player is open the display must not sleep (stronger than the jobs' blocker).
  ipcMain.handle('updates:get-state', () => updates.getState())
  ipcMain.handle('updates:check', () => updates.check())
  ipcMain.handle('updates:install', () => updates.install())
  ipcMain.handle('updates:open-release-page', () => updates.openReleasePage())
  ipcMain.handle('app:copy-text', (_, text: string) => clipboard.writeText(String(text ?? '')))
  ipcMain.handle('player:show-mode', (_, active: boolean) => {
    updates.setShowMode(active)
    if (active && showModeBlocker === null) {
      showModeBlocker = powerSaveBlocker.start('prevent-display-sleep')
      log.info('Show mode on: display sleep prevented')
    } else if (!active && showModeBlocker !== null) {
      powerSaveBlocker.stop(showModeBlocker)
      showModeBlocker = null
      log.info('Show mode off')
    }
  })
  ipcMain.handle(
    'app:get-info',
    (): AppInfo => ({
      version: app.getVersion(),
      platform: process.platform,
      arch: process.arch,
      locale: app.getLocale(),
      isPackaged: app.isPackaged
    })
  )
  sidecar.on('state', (state) => {
    mainWindow?.webContents.send('backend:state', state)
    jobWatcher.onBackendState(state)
  })
}

if (!app.requestSingleInstanceLock()) {
  app.quit()
} else {
  app.on('second-instance', () => {
    if (mainWindow) {
      if (mainWindow.isMinimized()) mainWindow.restore()
      mainWindow.focus()
    }
  })

  void app.whenReady().then(() => {
    log.info(`Set Pronto ${app.getVersion()} starting (${process.platform}/${process.arch})`)
    // Packaged macOS builds get the icon and name from the bundle; `pnpm dev` runs the stock
    // Electron.app, so set them here (the bold menu-bar title still comes from Electron's bundle).
    if (process.platform === 'darwin' && !app.isPackaged) app.dock?.setIcon(iconPath())
    app.setAboutPanelOptions({ applicationName: APP_NAME, applicationVersion: app.getVersion(), iconPath: iconPath() })
    registerIpc()
    buildMenu()
    sidecar.start()
    createWindow()
    updates.start()
    app.on('activate', () => {
      if (BrowserWindow.getAllWindows().length === 0) createWindow()
    })
  })

  app.on('window-all-closed', () => {
    if (process.platform !== 'darwin') app.quit()
  })
  app.on('before-quit', () => {
    updates.stop()
    jobWatcher.stop()
    sidecar.stop()
  })
}

process.on('uncaughtException', (err) => log.error('Uncaught exception', err))
