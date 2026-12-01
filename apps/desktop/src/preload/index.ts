import { contextBridge, ipcRenderer } from 'electron'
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
  getAppInfo: () => ipcRenderer.invoke('app:get-info')
}

contextBridge.exposeInMainWorld('setPronto', bridge)
