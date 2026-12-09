// Live stem mixer (pure, unit-tested). Every stems-mode song starts at the volumes saved for it;
// changes made during the show apply to that song only and are not saved. Muting keeps the
// fader position, so unmuting brings the stem back exactly where it was.

export type StemLevel = { name: string; volume: number }

export type SongMix = { levels: Record<string, number>; muted: string[] }
/** Live changes per setlist item id (items without changes are absent). */
export type MixerState = Record<string, SongMix>

export const MAX_VOLUME = 1.5

const clamp = (v: number) => Math.min(MAX_VOLUME, Math.max(0, v))

function songMix(state: MixerState, itemId: string, stems: StemLevel[]): SongMix {
  const own = state[itemId]
  const levels: Record<string, number> = {}
  for (const s of stems) levels[s.name] = own?.levels[s.name] ?? s.volume
  return { levels, muted: own?.muted ?? [] }
}

/** Fader position of every stem (live change or the saved volume). */
export function levelsFor(state: MixerState, itemId: string, stems: StemLevel[]): Record<string, number> {
  return songMix(state, itemId, stems).levels
}

export function isMuted(state: MixerState, itemId: string, stem: string): boolean {
  return state[itemId]?.muted.includes(stem) ?? false
}

/** What each stem actually plays at (0 when muted). */
export function volumesFor(state: MixerState, itemId: string, stems: StemLevel[]): Record<string, number> {
  const mix = songMix(state, itemId, stems)
  const out: Record<string, number> = {}
  for (const s of stems) out[s.name] = mix.muted.includes(s.name) ? 0 : mix.levels[s.name]
  return out
}

export function setLevel(state: MixerState, itemId: string, stems: StemLevel[], stem: string, volume: number): MixerState {
  const mix = songMix(state, itemId, stems)
  return { ...state, [itemId]: { ...mix, levels: { ...mix.levels, [stem]: clamp(volume) } } }
}

/** One fader back to the song's saved volume (double-click on it); mute stays as it is. */
export function resetLevel(state: MixerState, itemId: string, stems: StemLevel[], stem: string): MixerState {
  const saved = stems.find((s) => s.name === stem)?.volume ?? 1
  return setLevel(state, itemId, stems, stem, saved)
}

export function toggleMute(state: MixerState, itemId: string, stems: StemLevel[], stem: string): MixerState {
  const mix = songMix(state, itemId, stems)
  const muted = mix.muted.includes(stem) ? mix.muted.filter((m) => m !== stem) : [...mix.muted, stem]
  return { ...state, [itemId]: { ...mix, muted } }
}

/** Back to the volumes saved for the song. */
export function reset(state: MixerState, itemId: string): MixerState {
  const next = { ...state }
  delete next[itemId]
  return next
}

export function isChanged(state: MixerState, itemId: string, stems: StemLevel[]): boolean {
  const own = state[itemId]
  if (!own) return false
  return own.muted.length > 0 || stems.some((s) => Math.abs((own.levels[s.name] ?? s.volume) - s.volume) > 1e-6)
}
