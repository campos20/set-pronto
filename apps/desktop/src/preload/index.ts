import { contextBridge, ipcRenderer, webUtils } from 'electron'
import type { BackendState, SetProntoBridge } from '../shared/types'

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
  setShowMode: (active) => ipcRenderer.invoke('player:show-mode', active)
}

contextBridge.exposeInMainWorld('setPronto', bridge)
