// Types shared by main, preload and renderer.

export type BackendState =
  | { status: 'starting' }
  | { status: 'ready'; baseUrl: string; token: string }
  | { status: 'error'; errorCode: string }

export type AppInfo = {
  version: string
  platform: NodeJS.Platform
  arch: string
  locale: string
  isPackaged: boolean
}

export type SetProntoBridge = {
  getBackendState(): Promise<BackendState>
  onBackendState(callback: (state: BackendState) => void): () => void
  restartBackend(): Promise<void>
  openLogs(): Promise<void>
  getAppInfo(): Promise<AppInfo>
}
