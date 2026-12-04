import { describe, expect, it } from 'vitest'
import { canOfferRestart, isNewer, updateMode } from './update-policy'

describe('update policy', () => {
  it('only notifies on unsigned macOS, installs elsewhere, never in development', () => {
    expect(updateMode(false, 'win32', false)).toBe('off')
    expect(updateMode(true, 'darwin', false)).toBe('notify')
    expect(updateMode(true, 'darwin', true)).toBe('install')
    expect(updateMode(true, 'win32', false)).toBe('install')
    expect(updateMode(true, 'linux', false)).toBe('install')
  })
  it('never offers a restart during a show', () => {
    const ready = { status: 'ready' as const, version: '1.0.0' }
    expect(canOfferRestart(ready, false)).toBe(true)
    expect(canOfferRestart(ready, true)).toBe(false)
    expect(canOfferRestart({ status: 'none' }, false)).toBe(false)
  })
  it('only a newer SemVer version is an update', () => {
    expect(isNewer('0.1.0', '0.2.0')).toBe(true)
    expect(isNewer('0.1.0', '0.1.1-rc.1')).toBe(true)
    expect(isNewer('1.0.0-rc.2', '1.0.0')).toBe(true)
    expect(isNewer('0.2.0', '0.2.0')).toBe(false)
    expect(isNewer('0.2.0', '0.1.9')).toBe(false)
    expect(isNewer('0.2.0', 'latest')).toBe(false)
  })
})
