import { describe, expect, it } from 'vitest'
import { etaParts, formatBytes, formatDuration } from './format'

describe('format', () => {
  it('durations', () => {
    expect(formatDuration(0)).toBe('0:00')
    expect(formatDuration(65.4)).toBe('1:05')
    expect(formatDuration(null)).toBe('–:––')
  })
  it('bytes', () => {
    expect(formatBytes(59_074_342, 'en')).toBe('59 MB')
    expect(formatBytes(913_096_801, 'en')).toBe('913 MB')
    expect(formatBytes(1_552_000_000, 'pt-BR')).toBe('1,6 GB')
  })
  it('eta', () => {
    expect(etaParts(null)).toEqual({ key: 'unknown', count: 0 })
    expect(etaParts(12)).toEqual({ key: 'seconds', count: 15 })
    expect(etaParts(61)).toEqual({ key: 'minutes', count: 2 })
  })
})
