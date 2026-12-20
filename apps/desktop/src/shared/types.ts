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

export type UpdateState = (
  | { status: 'idle' | 'disabled' | 'checking' | 'none' }
  | { status: 'available'; version: string; mode: 'off' | 'notify' | 'install'; url: string }
  | { status: 'downloading'; version: string; percent: number }
  | { status: 'ready'; version: string }
  | { status: 'error'; message: string }
) & { canRestart: boolean }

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
  /** Native save dialog for a copy of a song's original file (`extension` without dot); null if cancelled. */
  pickAudioDestination(name: string, extension: string, title: string): Promise<string | null>
  /** Native save dialog for a lead sheet (.musicxml), starting in Documents; null if cancelled. */
  pickMusicXmlDestination(name: string, title: string): Promise<string | null>
  /** Open a .musicxml file in its default app; false if no app could open it. */
  openMusicXml(path: string): Promise<boolean>
  /** Keep the display awake while the live player is open. */
  setShowMode(active: boolean): Promise<void>
  getUpdateState(): Promise<UpdateState>
  onUpdateState(callback: (state: UpdateState) => void): () => void
  checkForUpdates(): Promise<void>
  installUpdate(): Promise<void>
  openReleasePage(): Promise<void>
  /** Copy text to the clipboard (diagnostic info). */
  copyText(text: string): Promise<void>
}
