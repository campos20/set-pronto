import { describe, expect, it } from 'vitest'
import { nextRestartDelay, parseReadyLine, splitLines } from './sidecar-protocol'

describe('parseReadyLine', () => {
  it('parses the ready event', () => {
    expect(parseReadyLine('{"event": "ready", "port": 54321}\n')).toEqual({ event: 'ready', port: 54321 })
  })
  it('ignores other output', () => {
    expect(parseReadyLine('INFO starting')).toBeNull()
    expect(parseReadyLine('{"event": "error"}')).toBeNull()
    expect(parseReadyLine('{"event": "ready", "port": 0}')).toBeNull()
    expect(parseReadyLine('{not json')).toBeNull()
  })
})

describe('splitLines', () => {
  it('keeps the unfinished remainder', () => {
    expect(splitLines('a\nb\r\nc')).toEqual({ lines: ['a', 'b'], rest: 'c' })
    expect(splitLines('partial')).toEqual({ lines: [], rest: 'partial' })
  })
})

describe('nextRestartDelay', () => {
  it('backs off and then gives up', () => {
    const now = 100_000
    expect(nextRestartDelay([now], now)).toBe(500)
    expect(nextRestartDelay([now - 2, now - 1, now], now)).toBe(2000)
    expect(nextRestartDelay([now - 3, now - 2, now - 1, now], now)).toBeNull()
  })
  it('forgets crashes outside the window', () => {
    const now = 1_000_000
    expect(nextRestartDelay([now - 120_000, now - 90_000, now - 61_000, now], now)).toBe(500)
  })
})
