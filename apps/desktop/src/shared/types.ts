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
  openLibraryFolder(): Promise<void>
  getAppInfo(): Promise<AppInfo>
  /** Native file picker for audio files; resolves to absolute paths (empty if cancelled). */
  pickAudioFiles(): Promise<string[]>
  /** Absolute path of a file dropped onto the window. */
  getPathForFile(file: File): string
  setLanguage(language: string): void
  /** Native folder picker (export destination); null if cancelled. */
  pickFolder(): Promise<string | null>
  showInFolder(path: string): Promise<void>
  /** Keep the display awake while the live player is open. */
  setShowMode(active: boolean): Promise<void>
}
