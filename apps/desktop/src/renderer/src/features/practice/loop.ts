// The part on repeat in practice mode: pure functions, unit-tested. Times are seconds of the
// original song ("source time"), so the loop and the cursor stay put when the speed changes.

export type Loop = { start: number; end: number }

/** Shorter than this is a slip of the hand, not a passage. */
export const MIN_LOOP_S = 0.25

/** A loop between two points in any order, inside the song; null when too short. */
export function makeLoop(a: number, b: number, duration: number): Loop | null {
  const start = Math.max(0, Math.min(a, b))
  const end = Math.min(duration, Math.max(a, b))
  return end - start >= MIN_LOOP_S ? { start, end } : null
}

export function inside(loop: Loop, t: number): boolean {
  return t >= loop.start && t < loop.end
}

/**
 * "Repeat from here" (A). Moves the start of the current loop, or, past its end (or with none),
 * remembers the point until the end is marked.
 */
export function markStart(loop: Loop | null, t: number): { loop: Loop | null; pending: number | null } {
  if (loop && loop.end - t >= MIN_LOOP_S) return { loop: { start: t, end: loop.end }, pending: null }
  return { loop, pending: t }
}

/** "Repeat up to here" (B): from the remembered start, else the current loop's, else the beginning. */
export function markEnd(loop: Loop | null, pending: number | null, t: number): Loop | null {
  for (const start of [pending, loop?.start, 0]) {
    if (start != null && t - start >= MIN_LOOP_S) return { start, end: t }
  }
  return null
}

export type Plan = { from: number; loop: Loop | null }

/**
 * What playing from `from` does: before the loop, play into it and stay there (a lead-in); inside,
 * repeat it; after it, play on to the end of the song.
 */
export function planFrom(from: number, loop: Loop | null): Plan {
  return { from, loop: loop && from < loop.end ? loop : null }
}

/** Where the song is after `elapsed` seconds of it were played following the plan. */
export function positionAt(plan: Plan, elapsed: number, duration: number): number {
  const { from, loop } = plan
  const t = from + Math.max(0, elapsed)
  if (!loop) return Math.min(t, duration)
  return t < loop.end ? t : loop.start + ((t - loop.start) % (loop.end - loop.start))
}

/**
 * Samples [start, end) ready to repeat without a click: the last `fade` samples blend into the ones
 * just before the start, so the end of one pass flows into the beginning of the next.
 */
export function loopSamples(data: Float32Array, start: number, end: number, fade: number): Float32Array<ArrayBuffer> {
  const out = new Float32Array(end - start)
  out.set(data.subarray(start, end))
  const n = Math.min(fade, start, Math.floor(out.length / 4))
  for (let i = 0; i < n; i++) {
    const mix = (i + 1) / (n + 1)
    const at = out.length - n + i
    out[at] = out[at] * (1 - mix) + data[start - n + i] * mix
  }
  return out
}
