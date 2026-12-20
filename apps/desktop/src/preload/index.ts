import { contextBridge, ipcRenderer, webUtils } from 'electron'
import type { BackendState, SetProntoBridge, UpdateState } from '../shared/types'

const bridge: SetProntoBridge = {
  getBackendState: () => ipcRenderer.invoke('backend:get-state'),
  onBackendState: (callback) => {
    const listener = (_: unknown, state: BackendState) => callback(state)
    ipcRenderer.on('backend:state', listener)
    return () => ipcRenderer.removeListener('backend:state', listener)
  },
  restartBackend: () => ipcRenderer.invoke('backend:restart'),
  openLogs: () => ipcRenderer.invoke('app:open-logs'),
  openLibraryFolder: () => ipcRenderer.invoke('app:open-library'),
  getAppInfo: () => ipcRenderer.invoke('app:get-info'),
  pickAudioFiles: () => ipcRenderer.invoke('dialog:pick-audio'),
  getPathForFile: (file) => webUtils.getPathForFile(file),
  setLanguage: (language) => ipcRenderer.send('app:set-language', language),
  pickFolder: () => ipcRenderer.invoke('dialog:pick-folder'),
  showInFolder: (path) => ipcRenderer.invoke('app:show-in-folder', path),
  pickAudioDestination: (name, extension, title) => ipcRenderer.invoke('dialog:save-audio', name, extension, title),
  pickMusicXmlDestination: (name, title) => ipcRenderer.invoke('dialog:save-musicxml', name, title),
  openMusicXml: (path) => ipcRenderer.invoke('app:open-musicxml', path),
  setShowMode: (active) => ipcRenderer.invoke('player:show-mode', active),
  getUpdateState: () => ipcRenderer.invoke('updates:get-state'),
  onUpdateState: (callback) => {
    const listener = (_: unknown, state: UpdateState) => callback(state)
    ipcRenderer.on('updates:state', listener)
    return () => ipcRenderer.removeListener('updates:state', listener)
  },
  checkForUpdates: () => ipcRenderer.invoke('updates:check'),
  installUpdate: () => ipcRenderer.invoke('updates:install'),
  openReleasePage: () => ipcRenderer.invoke('updates:open-release-page'),
  copyText: (text) => ipcRenderer.invoke('app:copy-text', text)
}

contextBridge.exposeInMainWorld('setPronto', bridge)
