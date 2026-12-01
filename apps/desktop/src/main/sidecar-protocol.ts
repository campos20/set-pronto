// Pure helpers for talking to the Python sidecar (unit-tested, no Electron imports).

export type ReadyEvent = { event: 'ready'; port: number }

/** Parse one stdout line from the sidecar. Returns the ready event or null for anything else. */
export function parseReadyLine(line: string): ReadyEvent | null {
  const trimmed = line.trim()
  if (!trimmed.startsWith('{')) return null
  try {
    const data = JSON.parse(trimmed) as Record<string, unknown>
    if (data.event === 'ready' && typeof data.port === 'number' && data.port > 0) {
      return { event: 'ready', port: data.port }
    }
  } catch {
    // not JSON; ignore
  }
  return null
}

/**
 * Restart policy: allow up to `maxRestarts` crashes inside `windowMs`, with growing delays.
 * Returns the delay before the next restart, or null to give up and show an error.
 */
export function nextRestartDelay(
  crashTimes: number[],
  now: number,
  maxRestarts = 3,
  windowMs = 60_000
): number | null {
  const recent = crashTimes.filter((t) => now - t < windowMs)
  if (recent.length > maxRestarts) return null
  return Math.min(500 * 2 ** (recent.length - 1), 5_000)
}

/** Split a growing stdout buffer into complete lines, returning the unfinished remainder. */
export function splitLines(buffer: string): { lines: string[]; rest: string } {
  const parts = buffer.split(/\r?\n/)
  const rest = parts.pop() ?? ''
  return { lines: parts, rest }
}
