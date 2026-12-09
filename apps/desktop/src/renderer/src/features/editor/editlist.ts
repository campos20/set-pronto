// Pure edit-list operations for the editor (unit-tested).
//
// The editor works on the timeline the user hears: the song after pitch/tempo ("timeline time").
// The backend stores edits in source time (so they survive tempo changes); `fromApi` / `toApi`
// convert using the tempo ratio. Fades are always in timeline seconds.

export type Seg = { start: number; end: number; fadeIn: number; fadeOut: number }
export type ApiSegment = { src_start: number; src_end: number; fade_in_s: number; fade_out_s: number }
export type ApiEdits = { version: number; segments: ApiSegment[] }

export const MIN_SEG = 0.05
const EPS = 1e-6

export function fromApi(edits: ApiEdits, tempo: number, duration: number): Seg[] {
  if (!edits.segments.length) return [{ start: 0, end: duration, fadeIn: 0, fadeOut: 0 }]
  return edits.segments
    .map((s) => ({
      start: Math.min(duration, s.src_start / tempo),
      end: Math.min(duration, s.src_end / tempo),
      fadeIn: s.fade_in_s,
      fadeOut: s.fade_out_s
    }))
    .filter((s) => s.end - s.start >= MIN_SEG)
}

export function isUntouched(segs: Seg[], duration: number): boolean {
  return (
    segs.length === 1 &&
    segs[0].start <= EPS &&
    segs[0].end >= duration - 1e-3 &&
    segs[0].fadeIn === 0 &&
    segs[0].fadeOut === 0
  )
}

export function toApi(segs: Seg[], tempo: number, duration: number): ApiEdits {
  if (isUntouched(segs, duration)) return { version: 1, segments: [] }
  const r = (x: number) => Math.round(x * 1e4) / 1e4
  return {
    version: 1,
    segments: segs.map((s) => ({
      src_start: r(s.start * tempo),
      src_end: r(s.end * tempo),
      fade_in_s: r(s.fadeIn),
      fade_out_s: r(s.fadeOut)
    }))
  }
}

/** Keep fades valid after a segment changed length. */
function clampFades(s: Seg): Seg {
  const len = s.end - s.start
  let { fadeIn, fadeOut } = s
  if (fadeIn + fadeOut > len) {
    const k = len / (fadeIn + fadeOut)
    fadeIn *= k
    fadeOut *= k
  }
  return { ...s, fadeIn, fadeOut }
}

function tidy(segs: Seg[]): Seg[] {
  return segs.filter((s) => s.end - s.start >= MIN_SEG).map(clampFades)
}

export function outputDuration(segs: Seg[]): number {
  return segs.reduce((sum, s) => sum + (s.end - s.start), 0)
}

export function segmentAt(segs: Seg[], t: number): number {
  return segs.findIndex((s) => t >= s.start - EPS && t <= s.end + EPS)
}

/** The song starts at t ("Começar aqui"): everything before t goes, and if t is in a removed part,
 * the audio from t up to the next kept part comes back (to fix a cut made too late). */
export function trimStart(segs: Seg[], t: number): Seg[] {
  const kept = segs.filter((s) => s.end > t).map((s) => (s.start < t ? { ...s, start: t } : s))
  if (kept.length && kept[0].start > t + EPS) kept[0] = { ...kept[0], start: t }
  return tidy(kept)
}

/** The song ends at t ("Terminar aqui"): everything after t goes, and if t is in a removed part,
 * the audio from the last kept part up to t comes back. */
export function trimEnd(segs: Seg[], t: number): Seg[] {
  const kept = segs.filter((s) => s.start < t).map((s) => (s.end > t ? { ...s, end: t } : s))
  const last = kept.length - 1
  if (last >= 0 && kept[last].end < t - EPS) kept[last] = { ...kept[last], end: t }
  return tidy(kept)
}

/** Split the segment under t into two (no-op at an edge). */
export function split(segs: Seg[], t: number): Seg[] {
  const i = segmentAt(segs, t)
  if (i < 0) return segs
  const s = segs[i]
  if (t - s.start < MIN_SEG || s.end - t < MIN_SEG) return segs
  const left = clampFades({ ...s, end: t, fadeOut: 0 })
  const right = clampFades({ ...s, start: t, fadeIn: 0 })
  return [...segs.slice(0, i), left, right, ...segs.slice(i + 1)]
}

/** Remove the time range [a, b] from whatever segments it touches. */
export function deleteRange(segs: Seg[], a: number, b: number): Seg[] {
  const [lo, hi] = a <= b ? [a, b] : [b, a]
  const out: Seg[] = []
  for (const s of segs) {
    if (s.end <= lo || s.start >= hi) {
      out.push(s)
      continue
    }
    if (s.start < lo) out.push({ ...s, end: lo, fadeOut: 0 })
    if (s.end > hi) out.push({ ...s, start: hi, fadeIn: 0 })
  }
  return tidy(out)
}

export function deleteSegment(segs: Seg[], index: number): Seg[] {
  return segs.filter((_, i) => i !== index)
}

export function setFade(segs: Seg[], index: number, which: 'in' | 'out', seconds: number): Seg[] {
  return segs.map((s, i) => {
    if (i !== index) return s
    const len = s.end - s.start
    const other = which === 'in' ? s.fadeOut : s.fadeIn
    const value = Math.max(0, Math.min(seconds, len - other))
    return which === 'in' ? { ...s, fadeIn: value } : { ...s, fadeOut: value }
  })
}

/** "Ending" helper: finish the song at t with a fade of `fadeSeconds` (0 = hard stop). */
export function endAt(segs: Seg[], t: number, fadeSeconds: number): Seg[] {
  const trimmed = trimEnd(segs, t)
  if (!trimmed.length) return trimmed
  return setFade(trimmed, trimmed.length - 1, 'out', fadeSeconds)
}

/** Nearest grid point within `tolerance` seconds, otherwise t itself. */
export function snap(t: number, grid: number[], tolerance: number): number {
  let best = t
  let dist = tolerance
  for (const g of grid) {
    const d = Math.abs(g - t)
    if (d <= dist) {
      best = g
      dist = d
    }
  }
  return best
}

/** Plain time grid used when no beats were detected. */
export function timeGrid(duration: number, step: number): number[] {
  const out: number[] = []
  for (let t = 0; t <= duration + EPS; t += step) out.push(Math.round(t * 1000) / 1000)
  return out
}

// ---- playback mapping (timeline time ↔ "edited" time the listener experiences) ----

/** Where in the edited result a timeline position falls (null if it is in a removed part). */
export function timelineToEdited(segs: Seg[], t: number): number | null {
  let acc = 0
  for (const s of segs) {
    if (t >= s.start - EPS && t <= s.end + EPS) return acc + Math.max(0, t - s.start)
    acc += s.end - s.start
  }
  return null
}

export function editedToTimeline(segs: Seg[], e: number): number {
  let acc = 0
  for (const s of segs) {
    const len = s.end - s.start
    if (e <= acc + len + EPS) return s.start + Math.max(0, e - acc)
    acc += len
  }
  return segs.length ? segs[segs.length - 1].end : 0
}

/** Pieces to schedule to play from timeline position `from` until `until` (exclusive of cuts). */
export function playbackPieces(
  segs: Seg[],
  from: number,
  until = Infinity
): { start: number; end: number; seg: number }[] {
  const pieces = []
  for (let i = 0; i < segs.length; i++) {
    const s = segs[i]
    const start = Math.max(s.start, from)
    const end = Math.min(s.end, until)
    if (end - start > EPS) pieces.push({ start, end, seg: i })
  }
  return pieces
}
