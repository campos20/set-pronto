import { describe, expect, it } from 'vitest'
import { initialState, needsConfirmation, reduce, type PlayerConfig, type PlayerState } from './machine'

const cfg = (between: ('stop' | 'auto')[], gapSeconds = 3): PlayerConfig => ({ between, gapSeconds })
const run = (c: PlayerConfig, ...events: Parameters<typeof reduce>[1][]) =>
  events.reduce<PlayerState>((s, e) => reduce(s, e, c), initialState)

describe('player', () => {
  it('stop-and-wait cues the next song after one ends', () => {
    const s = run(cfg(['stop', 'stop']), { type: 'toggle' }, { type: 'ended', now: 0 })
    expect(s).toEqual({ index: 1, phase: 'ready', gapEndsAt: null })
  })

  it('auto-advance counts down the gap, then plays', () => {
    const c = cfg(['auto', 'stop'], 3)
    const gap = run(c, { type: 'toggle' }, { type: 'ended', now: 1000 })
    expect(gap).toEqual({ index: 0, phase: 'gap', gapEndsAt: 4000 })
    expect(reduce(gap, { type: 'gapDone' }, c)).toEqual({ index: 1, phase: 'playing', gapEndsAt: null })
    expect(reduce(gap, { type: 'skipGap' }, c).phase).toBe('playing')
    expect(reduce(gap, { type: 'holdGap' }, c)).toEqual({ index: 1, phase: 'ready', gapEndsAt: null })
    expect(reduce(gap, { type: 'toggle' }, c).phase).toBe('playing') // space plays now
  })

  it('finishes after the last song and does not restart by accident', () => {
    const s = run(cfg(['auto']), { type: 'toggle' }, { type: 'ended', now: 0 })
    expect(s.phase).toBe('finished')
    expect(reduce(s, { type: 'toggle' }, cfg(['auto']))).toBe(s)
  })

  it('pause and resume keep the song', () => {
    const c = cfg(['stop', 'stop'])
    const paused = run(c, { type: 'toggle' }, { type: 'toggle' })
    expect(paused).toEqual({ index: 0, phase: 'paused', gapEndsAt: null })
    expect(reduce(paused, { type: 'toggle' }, c).phase).toBe('playing')
  })

  it('next/prev cue songs and stay in range', () => {
    const c = cfg(['stop', 'stop', 'stop'])
    expect(run(c, { type: 'next' }, { type: 'next' }, { type: 'next' }).index).toBe(2)
    expect(run(c, { type: 'prev' }).index).toBe(0)
    expect(run(c, { type: 'jump', index: 2 }).index).toBe(2)
    expect(run(c, { type: 'jump', index: 7 }).index).toBe(0)
  })

  it('interrupting a playing song needs confirmation', () => {
    const playing: PlayerState = { index: 0, phase: 'playing', gapEndsAt: null }
    expect(needsConfirmation(playing, 'next')).toBe(true)
    expect(needsConfirmation(playing, 'toggle')).toBe(false)
    expect(needsConfirmation({ ...playing, phase: 'ready' }, 'next')).toBe(false)
  })

  it('ignores a stray ended event when not playing', () => {
    const c = cfg(['stop', 'stop'])
    expect(reduce(initialState, { type: 'ended', now: 0 }, c)).toBe(initialState)
  })
})
