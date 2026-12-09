"""From detected beats and chord segments to a lead sheet: bars, key, sections and repeats.

Pure functions (no audio, no torch), unit-tested with small hand-made inputs. Assumes 4/4.

- Beats come from the beat tracker and chord segments from `chordnet` (both in source seconds).
- The downbeat is the beat phase where most chord changes land (chords usually change on beat 1).
- The song's settings apply: key change transposes every chord, tempo scales the BPM, and bars
  whose middle falls in a removed part of the edit list are left out.
- Repeated phrases (4 or 8 bars) become repeat signs; phrases that come back get letters (A, B).
"""

from __future__ import annotations

import bisect
import statistics
from collections.abc import Sequence
from dataclasses import dataclass, field

BEATS_PER_BAR = 4

# chordnet suffix -> (display text, MusicXML kind, triad class used for key detection)
QUALITIES: dict[str, tuple[str, str, str]] = {
    "maj": ("", "major", "maj"),
    "min": ("m", "minor", "min"),
    "7": ("7", "dominant", "maj"),
    "maj7": ("maj7", "major-seventh", "maj"),
    "min7": ("m7", "minor-seventh", "min"),
    "hdim7": ("m7(b5)", "half-diminished", "dim"),
    "dim7": ("dim7", "diminished-seventh", "dim"),
    "dim": ("dim", "diminished", "dim"),
    "aug": ("aug", "augmented", "aug"),
    "9": ("9", "dominant-ninth", "maj"),
    "maj9": ("maj9", "major-ninth", "maj"),
    "min9": ("m9", "minor-ninth", "min"),
    "11": ("11", "dominant-11th", "maj"),
    "13": ("13", "dominant-13th", "maj"),
    "sus4": ("sus4", "suspended-fourth", "sus"),
    "sus2": ("sus2", "suspended-second", "sus"),
    "sus4(b7)": ("7sus4", "suspended-fourth", "sus"),  # + added b7 (see musicxml)
}
# Bass of slash chords, in semitones above the root.
BASS_INTERVALS = {"2": 2, "b3": 3, "3": 4, "5": 7, "b7": 10}
_PCS = {"C": 0, "D": 2, "E": 4, "F": 5, "G": 7, "A": 9, "B": 11}


@dataclass(frozen=True)
class Chord:
    root: int  # pitch class 0-11
    quality: str  # key of QUALITIES
    bass: int | None = None  # pitch class of a slash bass, None when it is the root

    @classmethod
    def parse(cls, label: str) -> Chord | None:
        """'A:7' -> Chord(9, '7'); 'C:maj/3' -> C/E; 'N' -> None (no chord)."""
        if label in ("N", "X", ""):
            return None
        root_name, suffix = label.split(":", 1)
        root = _PCS[root_name[0]] + sum({"#": 1, "b": -1}[c] for c in root_name[1:])
        bass = None
        if "/" in suffix:
            suffix, interval = suffix.split("/", 1)
            bass = (root + BASS_INTERVALS[interval]) % 12
        if suffix not in QUALITIES:
            suffix = "maj"
        return cls(root % 12, suffix, bass)

    def transposed(self, semitones: int) -> Chord:
        return Chord(
            (self.root + semitones) % 12,
            self.quality,
            None if self.bass is None else (self.bass + semitones) % 12,
        )

    @property
    def triad(self) -> str:
        return QUALITIES[self.quality][2]


Span = tuple[int, Chord | None]  # (beats, chord)


@dataclass
class Bar:
    start_s: float
    end_s: float
    spans: list[Span]  # chords in this bar with their length in beats (sums to 4)

    @property
    def signature(self) -> tuple[Span, ...]:
        return tuple(self.spans)


@dataclass
class Measure:
    """One written bar."""

    spans: list[Span]
    label: str | None = None  # section letter shown above the bar
    repeat_start: bool = False
    repeat_end: bool = False
    times: int = 2  # how many times the repeat is played (with repeat_end)
    new_system: bool = False


@dataclass
class LeadSheet:
    title: str
    artist: str | None
    fifths: int  # key signature: sharps (>0) or flats (<0)
    mode: str  # "major" | "minor"
    bpm: float | None
    measures: list[Measure] = field(default_factory=list)


# ---- bars ------------------------------------------------------------------------------------


def _chord_at(starts: list[float], labels: list[str], t: float) -> str:
    i = bisect.bisect_right(starts, t) - 1
    return labels[i] if i >= 0 else "N"


def beat_chords(beats: Sequence[float], segments: Sequence[tuple[float, float, str]]) -> list[str]:
    """Chord label sounding in the middle of each beat."""
    if not beats:
        return []
    starts = [s[0] for s in segments]
    labels = [s[2] for s in segments]
    step = (
        statistics.median(b - a for a, b in zip(beats, beats[1:], strict=False))
        if len(beats) > 1
        else 0.5
    )
    out = []
    for i, b in enumerate(beats):
        nxt = beats[i + 1] if i + 1 < len(beats) else b + step
        out.append(_chord_at(starts, labels, (b + nxt) / 2))
    return out


def downbeat_phase(chords: Sequence[str]) -> int:
    """Beat offset (0-3) of the first downbeat: the phase where most chord changes happen."""
    score = [0] * BEATS_PER_BAR
    for i in range(1, len(chords)):
        if chords[i] != chords[i - 1]:
            score[i % BEATS_PER_BAR] += 1
    return max(range(BEATS_PER_BAR), key=lambda p: (score[p], -p))


def extend_beats(beats: Sequence[float], end_s: float) -> list[float]:
    """Continue the beat grid back to the start and on to `end_s`: beat trackers often start a
    few beats late and stop early, which would drop the first and last bars."""
    beats = list(beats)
    if len(beats) < 2:
        return beats
    step = statistics.median(b - a for a, b in zip(beats, beats[1:], strict=False))
    head = []
    t = beats[0] - step
    while t > -0.25 * step:
        head.append(max(t, 0.0))
        t -= step
    tail = []
    t = beats[-1] + step
    while t < end_s - 0.5 * step:
        tail.append(t)
        t += step
    return [*reversed(head), *beats, *tail]


def make_bars(beats: Sequence[float], segments: Sequence[tuple[float, float, str]]) -> list[Bar]:
    """Group beats into 4/4 bars starting at the detected downbeat (beats before it are dropped)."""
    if len(beats) < 2:
        return []
    beats = extend_beats(beats, segments[-1][1] if segments else beats[-1])
    chords = beat_chords(beats, segments)
    if len(chords) < BEATS_PER_BAR:
        return []
    phase = downbeat_phase(chords)
    step = statistics.median(b - a for a, b in zip(beats, beats[1:], strict=False))
    bars = []
    for first in range(phase, len(chords), BEATS_PER_BAR):
        labels = chords[first : first + BEATS_PER_BAR]
        if len(labels) < BEATS_PER_BAR // 2:
            break  # a stub at the end
        labels = labels + [labels[-1]] * (BEATS_PER_BAR - len(labels))
        nxt = first + BEATS_PER_BAR
        end = beats[nxt] if nxt < len(beats) else beats[first] + BEATS_PER_BAR * step
        bars.append(Bar(beats[first], end, _spans(labels)))
    return bars


def _spans(labels: Sequence[str]) -> list[Span]:
    spans: list[Span] = []
    for label in labels:
        chord = Chord.parse(label)
        if spans and spans[-1][1] == chord:
            spans[-1] = (spans[-1][0] + 1, chord)
        else:
            spans.append((1, chord))
    return spans


def tempo_bpm(beats: Sequence[float]) -> float | None:
    if len(beats) < 2:
        return None
    return 60.0 / statistics.median(b - a for a, b in zip(beats, beats[1:], strict=False))


def keep_edited(bars: list[Bar], kept: Sequence[tuple[float, float]] | None) -> list[Bar]:
    """Bars whose middle is inside a kept segment of the edit list (None: the whole song)."""
    if not kept:
        return bars
    return [b for b in bars if any(s <= (b.start_s + b.end_s) / 2 < e for s, e in kept)]


def transpose_bars(bars: list[Bar], semitones: int) -> list[Bar]:
    if semitones % 12 == 0:
        return bars
    return [
        Bar(b.start_s, b.end_s, [(n, c.transposed(semitones) if c else None) for n, c in b.spans])
        for b in bars
    ]


def trim_silence(bars: list[Bar]) -> list[Bar]:
    """Drop bars without any chord at the start and the end."""

    def empty(b: Bar) -> bool:
        return all(c is None for _, c in b.spans)

    start, end = 0, len(bars)
    while start < end and empty(bars[start]):
        start += 1
    while end > start and empty(bars[end - 1]):
        end -= 1
    return bars[start:end]


# ---- key -------------------------------------------------------------------------------------

_MAJOR_DIATONIC = (
    (0, "maj"), (2, "min"), (4, "min"), (5, "maj"), (7, "maj"), (9, "min"), (11, "dim"),
)  # fmt: skip
_MAJOR_SCALE = (0, 2, 4, 5, 7, 9, 11)


def _fifths_of_major(tonic: int) -> int:
    """Key signature of a major key: C=0, G=1, ... F#=6, F=-1, ... Db=-5."""
    f = (tonic * 7) % 12
    return f if f <= 6 else f - 12


def detect_key(bars: Sequence[Bar]) -> tuple[int, str]:
    """(fifths, mode) that best explains the chords, weighted by how long each one sounds."""
    weights: dict[tuple[int, str], float] = {}
    for bar in bars:
        for beats, chord in bar.spans:
            if chord is not None:
                k = (chord.root, chord.triad)
                weights[k] = weights.get(k, 0) + beats
    if not weights:
        return 0, "major"
    first = next((c for b in bars for _, c in b.spans if c), None)
    last = next((c for b in reversed(bars) for _, c in reversed(b.spans) if c), None)

    def score(tonic: int) -> float:
        total = 0.0
        diatonic = {((tonic + d) % 12, t) for d, t in _MAJOR_DIATONIC}
        scale = {(tonic + d) % 12 for d in _MAJOR_SCALE}
        for (root, triad), w in weights.items():
            if (root, triad) in diatonic:
                total += w
            elif (root, triad) == ((tonic + 4) % 12, "maj"):
                total += 0.5 * w  # V of the relative minor (harmonic minor)
            elif triad == "sus" and root in scale:
                total += 0.5 * w
        for c in (first, last):  # songs tend to start and end on the tonic
            if c and (c.root, c.triad) in ((tonic, "maj"), ((tonic + 9) % 12, "min")):
                total += 0.1 * sum(weights.values()) / 4
        return total

    tonic = max(range(12), key=lambda t: (score(t), weights.get((t, "maj"), 0)))
    relative = (tonic + 9) % 12
    major_w = weights.get((tonic, "maj"), 0) + sum(
        1 for c in (first, last) if c and (c.root, c.triad) == (tonic, "maj")
    )
    minor_w = weights.get((relative, "min"), 0) + sum(
        1 for c in (first, last) if c and (c.root, c.triad) == (relative, "min")
    )
    return _fifths_of_major(tonic), "minor" if minor_w > major_w else "major"


_LETTERS = "CDEFGAB"
_LETTER_PC = (0, 2, 4, 5, 7, 9, 11)


# Letter of the major tonic for each key signature (-5 = Db ... 6 = F#).
_TONIC_LETTER = {-5: "D", -4: "A", -3: "E", -2: "B", -1: "F", 0: "C", 1: "G", 2: "D", 3: "A",
                 4: "E", 5: "B", 6: "F"}  # fmt: skip
# Chromatic degrees (semitones above the major tonic) -> scale step they are written on:
# b3, #4, b6, b7 (borrowed chords, secondary dominants). b2/#1 depends on the key (see spell).
_CHROMATIC_STEP = {3: 2, 6: 3, 8: 5, 10: 6}


def spell(pc: int, fifths: int) -> tuple[str, int]:
    """(letter, alter) of a pitch class in a key: scale notes as the key signature writes them;
    other notes as b3, #4, b6 or b7 of the major key, and b2 (flat keys) or #1 (sharp keys)."""
    tonic_pc = (fifths * 7) % 12
    degree = (pc - tonic_pc) % 12
    if degree in _MAJOR_SCALE:
        steps = _MAJOR_SCALE.index(degree)
    elif degree == 1:
        steps = 0 if fifths >= 0 else 1
    else:
        steps = _CHROMATIC_STEP[degree]
    letter = _LETTERS[(_LETTERS.index(_TONIC_LETTER[fifths]) + steps) % 7]
    alter = (pc - _LETTER_PC[_LETTERS.index(letter)] + 6) % 12 - 6
    return letter, alter


def chord_name(chord: Chord | None, fifths: int) -> str:
    """Readable symbol, e.g. 'F#m', 'Bb7', 'D/F#', 'N.C.'."""
    if chord is None:
        return "N.C."

    def name(pc: int) -> str:
        letter, alter = spell(pc, fifths)
        return letter + {-2: "bb", -1: "b", 0: "", 1: "#", 2: "##"}[alter]

    text = name(chord.root) + QUALITIES[chord.quality][0]
    return text + (f"/{name(chord.bass)}" if chord.bass is not None else "")


def key_name(fifths: int, mode: str) -> str:
    """'D', 'F#m', 'Bb'... (the tonic chord of the key)."""
    tonic = (fifths * 7 + (9 if mode == "minor" else 0)) % 12
    return chord_name(Chord(tonic, "min" if mode == "minor" else "maj"), fifths)


# ---- sections and repeats --------------------------------------------------------------------

PHRASE_LENGTHS = (4, 8)


@dataclass
class Block:
    start: int  # bar index
    length: int  # bars in one pass
    times: int  # passes (>= 2 for a repeat)


def find_blocks(bars: Sequence[Bar]) -> list[Block]:
    """Split bars into phrases; consecutive identical phrases (4 or 8 bars) become one repeat.

    When no repeat starts here, the next 1-3 bars are tried (intros and pickups shift phrases);
    otherwise the next 4 bars form a plain phrase.
    """
    sig = [b.signature for b in bars]
    n = len(sig)

    def repeat_at(i: int) -> Block | None:
        best: Block | None = None
        for length in PHRASE_LENGTHS:
            times = 1
            while (
                i + (times + 1) * length <= n
                and sig[i + times * length : i + (times + 1) * length] == sig[i : i + length]
            ):
                times += 1
            if times >= 2 and (best is None or times * length > best.times * best.length):
                best = Block(i, length, times)
        return best

    blocks: list[Block] = []
    i = 0
    while i < n:
        found = None
        for d in range(4):
            if i + d < n and (found := repeat_at(i + d)):
                break
        if found:
            if found.start > i:
                blocks.append(Block(i, found.start - i, 1))
            blocks.append(found)
            i = found.start + found.length * found.times
        else:
            length = min(4, n - i)
            blocks.append(Block(i, length, 1))
            i += length
    return blocks


def _similar(a: Sequence, b: Sequence) -> bool:
    if len(a) != len(b) or not a:
        return False
    return sum(x == y for x, y in zip(a, b, strict=True)) / len(a) >= 0.75


def label_blocks(bars: Sequence[Bar], blocks: Sequence[Block]) -> list[str | None]:
    """Letter per block for phrases that come back (repeated or similar elsewhere), else None."""
    units = [tuple(b.signature for b in bars[k.start : k.start + k.length]) for k in blocks]
    groups: list[int] = []
    reps: list[tuple] = []
    for u in units:
        for g, r in enumerate(reps):
            if _similar(u, r):
                groups.append(g)
                break
        else:
            reps.append(u)
            groups.append(len(reps) - 1)
    counts: dict[int, int] = {}
    for g, k in zip(groups, blocks, strict=True):
        counts[g] = counts.get(g, 0) + k.times
    letters: dict[int, str] = {}
    out: list[str | None] = []
    for g in groups:
        if counts[g] < 2:
            out.append(None)
            continue
        if g not in letters:
            letters[g] = chr(ord("A") + len(letters)) if len(letters) < 26 else "?"
        out.append(letters[g])
    return out


def measures_from(bars: Sequence[Bar]) -> list[Measure]:
    blocks = find_blocks(bars)
    labels = label_blocks(bars, blocks)
    out: list[Measure] = []
    previous: str | None = None
    for block, label in zip(blocks, labels, strict=True):
        for j in range(block.length):
            bar = bars[block.start + j]
            m = Measure(spans=list(bar.spans), new_system=j % 4 == 0 and bool(out))
            if j == 0:
                if label and label != previous:
                    m.label = label
                if block.times >= 2:
                    m.repeat_start = True
            if j == block.length - 1 and block.times >= 2:
                m.repeat_end = True
                m.times = block.times
            out.append(m)
        previous = label
    return out


# ---- everything ------------------------------------------------------------------------------


def build(
    *,
    title: str,
    artist: str | None,
    beats: Sequence[float],
    segments: Sequence[tuple[float, float, str]],
    pitch_semitones: float = 0.0,
    tempo_ratio: float = 1.0,
    kept: Sequence[tuple[float, float]] | None = None,
) -> LeadSheet:
    bars = make_bars(beats, segments)
    bars = keep_edited(bars, kept)
    bars = transpose_bars(bars, round(pitch_semitones))
    bars = trim_silence(bars)
    fifths, mode = detect_key(bars)
    bpm = tempo_bpm(beats)
    return LeadSheet(
        title=title,
        artist=artist,
        fifths=fifths,
        mode=mode,
        bpm=round(bpm * tempo_ratio) if bpm else None,
        measures=measures_from(bars),
    )
