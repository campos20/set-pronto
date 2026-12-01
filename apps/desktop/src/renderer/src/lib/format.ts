export function formatDuration(seconds: number | null | undefined): string {
  if (seconds == null || !isFinite(seconds)) return '–:––'
  const s = Math.max(0, Math.round(seconds))
  const m = Math.floor(s / 60)
  return `${m}:${String(s % 60).padStart(2, '0')}`
}

export function formatBytes(bytes: number, locale: string): string {
  const units = ['B', 'KB', 'MB', 'GB']
  let value = bytes
  let i = 0
  while (value >= 1000 && i < units.length - 1) {
    value /= 1000
    i++
  }
  const digits = i >= 3 ? 1 : 0
  return `${value.toLocaleString(locale, { maximumFractionDigits: digits })} ${units[i]}`
}

/** Rough, friendly remaining-time label key + count, e.g. {key: 'minutes', count: 3}. */
export function etaParts(seconds: number | null | undefined): { key: 'seconds' | 'minutes' | 'unknown'; count: number } {
  if (seconds == null || !isFinite(seconds) || seconds < 0) return { key: 'unknown', count: 0 }
  if (seconds < 60) return { key: 'seconds', count: Math.max(5, Math.ceil(seconds / 5) * 5) }
  return { key: 'minutes', count: Math.ceil(seconds / 60) }
}
