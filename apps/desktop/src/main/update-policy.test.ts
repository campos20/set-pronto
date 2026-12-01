import { describe, expect, it } from 'vitest'
import { canOfferRestart, updateMode } from './update-policy'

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
})
