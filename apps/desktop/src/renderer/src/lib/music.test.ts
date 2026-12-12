import { describe, expect, it } from 'vitest'
import { keyChords, keyName, relativeKey, transposeKey, type Key } from './music'

const G: Key = { tonic: 7, mode: 'major' }
const Em: Key = { tonic: 4, mode: 'minor' }

describe('keys', () => {
  it('names and transposes', () => {
    expect(keyName(G)).toBe('G')
    expect(keyName(Em)).toBe('Em')
    expect(keyName(transposeKey(G, 2))).toBe('A')
    expect(keyName(transposeKey(G, -8))).toBe('B')
    expect(keyName(transposeKey(Em, 1))).toBe('Fm')
  })

  it('spells every key like the lead sheets', () => {
    const all = (mode: Key['mode']) => Array.from({ length: 12 }, (_, tonic) => keyName({ tonic, mode })).join(' ')
    expect(all('major')).toBe('C Db D Eb E F F# G Ab A Bb B')
    expect(all('minor')).toBe('Cm C#m Dm D#m Em Fm F#m Gm G#m Am Bbm Bm')
  })

  it('finds the relative key, both ways', () => {
    expect(relativeKey(G)).toEqual(Em)
    expect(relativeKey(Em)).toEqual(G)
  })

  it('lists the chords of the key from its tonic', () => {
    expect(keyChords(G).join(' ')).toBe('G Am Bm C D Em F#°')
    expect(keyChords(Em).join(' ')).toBe('Em F#° G Am Bm C D')
    expect(keyChords({ tonic: 5, mode: 'major' }).join(' ')).toBe('F Gm Am Bb C Dm E°')
  })
})
