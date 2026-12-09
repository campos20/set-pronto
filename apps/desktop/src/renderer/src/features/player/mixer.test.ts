import { describe, expect, it } from 'vitest'
import { isChanged, isMuted, levelsFor, MAX_VOLUME, reset, resetLevel, setLevel, toggleMute, volumesFor, type MixerState, type StemLevel } from './mixer'

const stems: StemLevel[] = [
  { name: 'vocals', volume: 1 },
  { name: 'drums', volume: 0 },
  { name: 'bass', volume: 0.5 }
]

describe('live mixer', () => {
  it('starts at the volumes saved for the song', () => {
    expect(volumesFor({}, 'a', stems)).toEqual({ vocals: 1, drums: 0, bass: 0.5 })
    expect(isChanged({}, 'a', stems)).toBe(false)
  })

  it('changes one song only and clamps the fader', () => {
    let s: MixerState = setLevel({}, 'a', stems, 'drums', 0.8)
    s = setLevel(s, 'a', stems, 'vocals', 9)
    expect(volumesFor(s, 'a', stems)).toEqual({ vocals: MAX_VOLUME, drums: 0.8, bass: 0.5 })
    expect(volumesFor(s, 'b', stems)).toEqual({ vocals: 1, drums: 0, bass: 0.5 })
    expect(setLevel({}, 'a', stems, 'bass', -1).a.levels.bass).toBe(0)
    expect(isChanged(s, 'a', stems)).toBe(true)
  })

  it('mutes without losing the fader position', () => {
    let s = setLevel({}, 'a', stems, 'bass', 0.7)
    s = toggleMute(s, 'a', stems, 'bass')
    expect(isMuted(s, 'a', 'bass')).toBe(true)
    expect(volumesFor(s, 'a', stems).bass).toBe(0)
    expect(levelsFor(s, 'a', stems).bass).toBe(0.7)
    s = toggleMute(s, 'a', stems, 'bass')
    expect(volumesFor(s, 'a', stems).bass).toBe(0.7)
  })

  it('a mute alone counts as a change; reset goes back to the saved mix', () => {
    const s = toggleMute({}, 'a', stems, 'vocals')
    expect(isChanged(s, 'a', stems)).toBe(true)
    expect(volumesFor(reset(s, 'a'), 'a', stems)).toEqual({ vocals: 1, drums: 0, bass: 0.5 })
    expect(isChanged(reset(s, 'a'), 'a', stems)).toBe(false)
  })

  it('double-click puts one fader back at its saved volume and keeps the mute', () => {
    let s: MixerState = setLevel({}, 'a', stems, 'bass', 1.2)
    s = setLevel(s, 'a', stems, 'vocals', 0.3)
    s = toggleMute(s, 'a', stems, 'bass')
    s = resetLevel(s, 'a', stems, 'bass')
    expect(levelsFor(s, 'a', stems)).toEqual({ vocals: 0.3, drums: 0, bass: 0.5 })
    expect(isMuted(s, 'a', 'bass')).toBe(true)
  })
})
