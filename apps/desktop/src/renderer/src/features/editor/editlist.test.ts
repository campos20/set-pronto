import { describe, expect, it } from 'vitest'
import {
  deleteRange,
  editedToTimeline,
  endAt,
  fromApi,
  isUntouched,
  outputDuration,
  playbackPieces,
  setFade,
  snap,
  split,
  timeGrid,
  timelineToEdited,
  toApi,
  trimEnd,
  trimStart,
  type Seg
} from './editlist'

const whole = (d = 10): Seg[] => [{ start: 0, end: d, fadeIn: 0, fadeOut: 0 }]

describe('api conversion', () => {
  it('empty list is the whole untouched song and round-trips to empty', () => {
    const segs = fromApi({ version: 1, segments: [] }, 1.25, 8)
    expect(segs).toEqual(whole(8))
    expect(toApi(segs, 1.25, 8)).toEqual({ version: 1, segments: [] })
  })
  it('converts between source and timeline time with the tempo', () => {
    // tempo 1.25: source 2..4 s plays at 1.6..3.2 s
    const segs = fromApi({ version: 1, segments: [{ src_start: 2, src_end: 4, fade_in_s: 0.5, fade_out_s: 0 }] }, 1.25, 8)
    expect(segs[0].start).toBeCloseTo(1.6)
    expect(segs[0].end).toBeCloseTo(3.2)
    expect(segs[0].fadeIn).toBe(0.5)
    expect(toApi(segs, 1.25, 8).segments[0]).toEqual({ src_start: 2, src_end: 4, fade_in_s: 0.5, fade_out_s: 0 })
  })
})

describe('editing', () => {
  it('trims start and end', () => {
    const segs = trimEnd(trimStart(whole(), 2), 7)
    expect(segs).toEqual([{ start: 2, end: 7, fadeIn: 0, fadeOut: 0 }])
    expect(isUntouched(segs, 10)).toBe(false)
  })
  it('start/end here in a removed part bring the audio back up to the cursor', () => {
    const cut = trimEnd(trimStart(whole(), 4), 7) // kept 4..7
    expect(trimStart(cut, 1)).toEqual([{ start: 1, end: 7, fadeIn: 0, fadeOut: 0 }])
    expect(trimEnd(cut, 9)).toEqual([{ start: 4, end: 9, fadeIn: 0, fadeOut: 0 }])
    // In a gap between two kept parts: the song starts (or ends) right at the cursor.
    const gap = deleteRange(whole(), 3, 6) // kept 0..3 and 6..10
    expect(trimStart(gap, 5).map((x) => [x.start, x.end])).toEqual([[5, 10]])
    expect(trimEnd(gap, 4).map((x) => [x.start, x.end])).toEqual([[0, 4]])
    // The fade-out ending works from a removed part too.
    expect(endAt(cut, 9, 2)).toEqual([{ start: 4, end: 9, fadeIn: 0, fadeOut: 2 }])
  })
  it('splits and ignores splits at an edge', () => {
    const segs = split(whole(), 4)
    expect(segs.map((s) => [s.start, s.end])).toEqual([
      [0, 4],
      [4, 10]
    ])
    expect(split(segs, 4.01)).toBe(segs)
  })
  it('deletes a range across segments, keeping outer fades', () => {
    const start = setFade(setFade(split(whole(), 5), 0, 'in', 1), 1, 'out', 2)
    const segs = deleteRange(start, 7, 3)
    expect(segs.map((s) => [s.start, s.end, s.fadeIn, s.fadeOut])).toEqual([
      [0, 3, 1, 0],
      [7, 10, 0, 2]
    ])
    expect(outputDuration(segs)).toBe(6)
  })
  it('clamps fades to the segment', () => {
    const segs = setFade(setFade(whole(4), 0, 'in', 3), 0, 'out', 3)
    expect(segs[0].fadeIn).toBe(3)
    expect(segs[0].fadeOut).toBe(1)
  })
  it('ending helper: fade or hard stop', () => {
    expect(endAt(whole(), 8, 2)).toEqual([{ start: 0, end: 8, fadeIn: 0, fadeOut: 2 }])
    expect(endAt(whole(), 8, 0)[0].fadeOut).toBe(0)
  })
})

describe('snapping', () => {
  it('snaps within tolerance only', () => {
    expect(snap(1.04, [0, 1, 2], 0.1)).toBe(1)
    expect(snap(1.5, [0, 1, 2], 0.1)).toBe(1.5)
    expect(timeGrid(2, 0.5)).toEqual([0, 0.5, 1, 1.5, 2])
  })
})

describe('playback mapping', () => {
  const segs = deleteRange(whole(10), 3, 7) // keep 0-3 and 7-10
  it('maps timeline ↔ edited time and skips cuts', () => {
    expect(timelineToEdited(segs, 8)).toBe(4)
    expect(timelineToEdited(segs, 5)).toBeNull()
    expect(editedToTimeline(segs, 4)).toBe(8)
    expect(editedToTimeline(segs, 99)).toBe(10)
  })
  it('lists the pieces to play from a position', () => {
    expect(playbackPieces(segs, 2)).toEqual([
      { start: 2, end: 3, seg: 0 },
      { start: 7, end: 10, seg: 1 }
    ])
    expect(playbackPieces(segs, 2, 8)).toEqual([
      { start: 2, end: 3, seg: 0 },
      { start: 7, end: 8, seg: 1 }
    ])
  })
})
