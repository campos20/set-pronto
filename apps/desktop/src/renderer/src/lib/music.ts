// Names of keys and chords, spelled like the lead sheets do (backend leadsheet/sheet.py).

export type Key = { tonic: number; mode: 'major' | 'minor' }

const LETTERS = 'CDEFGAB'
const LETTER_PC = [0, 2, 4, 5, 7, 9, 11]
const MAJOR_SCALE = [0, 2, 4, 5, 7, 9, 11]
const MAJOR_NAMES = ['C', 'Db', 'D', 'Eb', 'E', 'F', 'F#', 'G', 'Ab', 'A', 'Bb', 'B']
const TRIADS = ['', 'm', 'm', '', '', 'm', '°']

const mod12 = (n: number) => ((n % 12) + 12) % 12

export function transposeKey(key: Key, semitones: number): Key {
  return { ...key, tonic: mod12(key.tonic + Math.round(semitones)) }
}

/** The key with the same notes: Em for G, G for Em. */
export function relativeKey(key: Key): Key {
  return key.mode === 'major' ? { tonic: mod12(key.tonic + 9), mode: 'minor' } : { tonic: mod12(key.tonic + 3), mode: 'major' }
}

/** The seven chords made of the key's notes, starting on its tonic: G Am Bm C D Em F#°. */
export function keyChords(key: Key): string[] {
  const major = key.mode === 'major' ? key.tonic : relativeKey(key).tonic
  const first = LETTERS.indexOf(MAJOR_NAMES[major][0])
  const chords = MAJOR_SCALE.map((step, i) => {
    const letter = (first + i) % 7
    const alter = mod12(major + step - LETTER_PC[letter] + 6) - 6
    return LETTERS[letter] + (alter > 0 ? '#' : 'b').repeat(Math.abs(alter)) + TRIADS[i]
  })
  const from = key.mode === 'major' ? 0 : 5
  return [...chords.slice(from), ...chords.slice(0, from)]
}

/** The key as a chord symbol: 'G', 'F#m', 'Bb'. */
export function keyName(key: Key): string {
  return keyChords(key)[0]
}
