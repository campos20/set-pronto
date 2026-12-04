// Pure update rules (unit-tested): what the app may do about updates on this platform.

import { compareSemver, isSemver } from '../shared/semver'

export type UpdateMode = 'off' | 'notify' | 'install'

export type UpdateState =
  | { status: 'idle' }
  | { status: 'disabled' } // development builds: never checked
  | { status: 'checking' }
  | { status: 'none' }
  | { status: 'available'; version: string; mode: UpdateMode; url: string }
  | { status: 'downloading'; version: string; percent: number }
  | { status: 'ready'; version: string }
  | { status: 'error'; message: string }

/**
 * - Development builds never update.
 * - macOS builds are unsigned: macOS refuses to auto-install them, so we only tell the user.
 * - Windows and Linux download in the background and install when the user restarts.
 */
export function updateMode(isPackaged: boolean, platform: NodeJS.Platform, signedMac: boolean): UpdateMode {
  if (!isPackaged) return 'off'
  if (platform === 'darwin') return signedMac ? 'install' : 'notify'
  return 'install'
}

/** Only a strictly newer SemVer version counts as an update (never a downgrade or a re-install). */
export function isNewer(current: string, candidate: string): boolean {
  return isSemver(current) && isSemver(candidate) && compareSemver(candidate, current) > 0
}

/** Never offer to restart while the live player is open. */
export function canOfferRestart(state: UpdateState, showMode: boolean): boolean {
  return state.status === 'ready' && !showMode
}

export const RELEASES_URL = 'https://github.com/campos20/set-pronto/releases/latest'
