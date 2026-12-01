import { app, BrowserWindow, dialog, ipcMain, Menu, powerSaveBlocker, shell, type MenuItemConstructorOptions } from 'electron'
import { join } from 'node:path'
import type { AppInfo } from '../shared/types'
import { JobWatcher } from './job-watcher'
import { log, logDir } from './logger'
import { Sidecar } from './sidecar'

// Separate profile for tests/parallel dev runs; must happen before the single-instance lock.
if (process.env.SET_PRONTO_USER_DATA_DIR) app.setPath('userData', process.env.SET_PRONTO_USER_DATA_DIR)

const sidecar = new Sidecar()
const jobWatcher = new JobWatcher()

const AUDIO_EXTENSIONS = ['mp3', 'wav', 'flac', 'm4a', 'aac', 'ogg', 'aif', 'aiff']
let mainWindow: BrowserWindow | null = null
let showModeBlocker: number | null = null

function createWindow(): void {
  mainWindow = new BrowserWindow({
    width: 1200,
    height: 800,
    minWidth: 900,
    minHeight: 600,
    title: 'Set Pronto',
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
      submenu: [{ label: app.getLocale().startsWith('pt') ? 'Abrir logs' : 'Open logs', click: openLogs }]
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
  // While the live player is open the display must not sleep (stronger than the jobs' blocker).
  ipcMain.handle('player:show-mode', (_, active: boolean) => {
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
    registerIpc()
    buildMenu()
    sidecar.start()
    createWindow()
    app.on('activate', () => {
      if (BrowserWindow.getAllWindows().length === 0) createWindow()
    })
  })

  app.on('window-all-closed', () => {
    if (process.platform !== 'darwin') app.quit()
  })
  app.on('before-quit', () => {
    jobWatcher.stop()
    sidecar.stop()
  })
}

process.on('uncaughtException', (err) => log.error('Uncaught exception', err))
