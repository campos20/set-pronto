import { describe, expect, it } from 'vitest'
import { loopSamples, makeLoop, markEnd, markStart, planFrom, positionAt } from './loop'

const loop = { start: 10, end: 14 }

describe('making a loop', () => {
  it('accepts both directions, stays inside the song and ignores slips', () => {
    expect(makeLoop(14, 10, 60)).toEqual(loop)
    expect(makeLoop(-3, 100, 60)).toEqual({ start: 0, end: 60 })
    expect(makeLoop(10, 10.1, 60)).toBeNull()
  })

  it('marks A and B while listening', () => {
    expect(markStart(null, 20)).toEqual({ loop: null, pending: 20 })
    expect(markEnd(null, 20, 25)).toEqual({ start: 20, end: 25 })
    // Adjusting the current loop.
    expect(markStart(loop, 12)).toEqual({ loop: { start: 12, end: 14 }, pending: null })
    expect(markEnd(loop, null, 12)).toEqual({ start: 10, end: 12 })
    // A later passage: A after the current loop waits for B.
    expect(markStart(loop, 30)).toEqual({ loop, pending: 30 })
    // B before the remembered A falls back to the loop's start, then the song's.
    expect(markEnd(loop, 30, 13)).toEqual({ start: 10, end: 13 })
    expect(markEnd(null, null, 5)).toEqual({ start: 0, end: 5 })
    expect(markEnd(null, null, 0.1)).toBeNull()
  })
})

describe('position while playing', () => {
  it('repeats the loop, with a lead-in when started before it', () => {
    const lead = planFrom(8, loop)
    expect(positionAt(lead, 1, 60)).toBe(9)
    expect(positionAt(lead, 5, 60)).toBe(13)
    expect(positionAt(lead, 7, 60)).toBe(11)
    const within = planFrom(13, loop)
    expect(positionAt(within, 1, 60)).toBe(10)
    expect(positionAt(within, 10, 60)).toBe(11)
  })

  it('plays to the end without a loop or after it', () => {
    expect(planFrom(14, loop).loop).toBeNull()
    expect(positionAt(planFrom(50, loop), 30, 60)).toBe(60)
    expect(positionAt(planFrom(5, null), 2, 60)).toBe(7)
  })
})

describe('loopSamples', () => {
  it('ends close to the sample before the start, so the join is continuous', () => {
    const ramp = Float32Array.from({ length: 1000 }, (_, i) => i / 1000)
    const out = loopSamples(ramp, 400, 800, 40)
    expect(out.length).toBe(400)
    expect(out[0]).toBeCloseTo(0.4)
    expect(out[359]).toBeCloseTo(0.759) // untouched before the fade
    expect(Math.abs(out[399] - out[0])).toBeLessThan(0.02) // was 0.4 without the fade
  })

  it('works at the very start of the song (nothing before it to blend)', () => {
    const ones = new Float32Array(100).fill(1)
    expect([...loopSamples(ones, 0, 50, 40)]).toEqual([...new Float32Array(50).fill(1)])
  })
})
