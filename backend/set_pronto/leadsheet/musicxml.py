"""Write a LeadSheet as MusicXML 4.0 (opens in MuseScore, Finale, Sibelius, Dorico, ...).

One treble-clef part with a chord symbol where each chord starts and rests for the beats it
lasts (the musician fills in the notes they play), or the transcribed melody in solo bars. Section
letters are rehearsal marks; repeats are repeat barlines ("3x" above the bar when played more than
twice).

Melodies come as notes on a sixteenth grid; `notate` splits them into values a musician reads:
dotted values on the beat, ties at the middle of the bar and where the chord changes, rests split
on beats.
"""

from __future__ import annotations

import xml.etree.ElementTree as ET
from dataclasses import dataclass

from .sheet import (
    QUALITIES,
    STEPS_PER_BAR,
    STEPS_PER_BEAT,
    Chord,
    LeadSheet,
    Measure,
    NoteEv,
    spell,
)

DOCTYPE = (
    '<!DOCTYPE score-partwise PUBLIC "-//Recordare//DTD MusicXML 4.0 Partwise//EN" '
    '"http://www.musicxml.org/dtds/partwise.dtd">'
)
DIVISIONS = STEPS_PER_BEAT  # divisions per quarter note: one per sixteenth
# Length in sixteenths -> (note type, dotted), longest first
VALUES = {
    16: ("whole", False), 12: ("half", True), 8: ("half", False), 6: ("quarter", True),
    4: ("quarter", False), 3: ("eighth", True), 2: ("eighth", False), 1: ("16th", False),
}  # fmt: skip
HALF_BAR = STEPS_PER_BAR // 2


@dataclass(frozen=True)
class Piece:
    """One written note or rest: a single value, maybe tied to its neighbours."""

    start: int
    length: int
    pitch: int | None
    tie_start: bool = False
    tie_stop: bool = False


def _fits(pos: int, length: int) -> bool:
    """Values of a beat or longer start on a beat; shorter ones stay inside their beat."""
    if length >= STEPS_PER_BEAT:
        return pos % STEPS_PER_BEAT == 0
    return pos % STEPS_PER_BEAT + length <= STEPS_PER_BEAT


def _values(start: int, length: int) -> list[tuple[int, int]]:
    out, pos, left = [], start, length
    while left > 0:
        v = next(v for v in VALUES if v <= left and _fits(pos, v))
        out.append((pos, v))
        pos += v
        left -= v
    return out


def notate(events: tuple[NoteEv, ...], chord_starts: set[int]) -> list[Piece]:
    """Written notes and rests for a bar's events (sixteenths). Notes break where a chord starts
    (so its symbol sits on a note) and at the middle of the bar unless they start on beat 1;
    rests break on every beat except a whole-bar rest or a half-bar rest on beat 1 or 3."""
    pieces: list[Piece] = []
    for ev in events:
        end = ev.start + ev.length
        if ev.pitch is None:
            whole = ev.start == 0 and ev.length == STEPS_PER_BAR
            half = ev.start in (0, HALF_BAR) and ev.length == HALF_BAR
            cuts = set() if whole or half else set(range(STEPS_PER_BEAT, end, STEPS_PER_BEAT))
        else:
            cuts = {HALF_BAR} if ev.start != 0 else set()
        cuts |= chord_starts
        bounds = [ev.start, *sorted(c for c in cuts if ev.start < c < end), end]
        parts = [p for a, b in zip(bounds, bounds[1:], strict=False) for p in _values(a, b - a)]
        for i, (pos, v) in enumerate(parts):
            first, last = i == 0, i == len(parts) - 1
            tied = ev.pitch is not None
            pieces.append(
                Piece(
                    pos,
                    v,
                    ev.pitch,
                    tie_start=tied and (not last or ev.tie_start),
                    tie_stop=tied and (not first or ev.tie_stop),
                )
            )
    return pieces


def _sub(parent: ET.Element, tag: str, value: str | int | None = None, **attrib: str) -> ET.Element:
    el = ET.SubElement(parent, tag, attrib)
    if value is not None:
        el.text = str(value)
    return el


def _pitch(parent: ET.Element, prefix: str, pc: int, fifths: int) -> None:
    letter, alter = spell(pc, fifths)
    _sub(parent, f"{prefix}-step", letter)
    if alter:
        _sub(parent, f"{prefix}-alter", alter)


def _harmony(parent: ET.Element, chord: Chord | None, fifths: int) -> None:
    h = _sub(parent, "harmony")
    if chord is None:
        root = _sub(h, "root")
        _sub(root, "root-step", "C")
        _sub(h, "kind", "none", text="N.C.")
        return
    text, kind, _ = QUALITIES[chord.quality]
    _pitch(_sub(h, "root"), "root", chord.root, fifths)
    _sub(h, "kind", kind, text=text)
    if chord.bass is not None:
        _pitch(_sub(h, "bass"), "bass", chord.bass, fifths)
    if chord.quality == "sus4(b7)":
        degree = _sub(h, "degree")
        _sub(degree, "degree-value", 7)
        _sub(degree, "degree-alter", -1)
        _sub(degree, "degree-type", "add")


def _note(parent: ET.Element, piece: Piece, fifths: int, whole_bar_rest: bool = False) -> None:
    note = _sub(parent, "note")
    if piece.pitch is None:
        if whole_bar_rest:
            _sub(note, "rest", measure="yes")
        else:
            _sub(note, "rest")
    else:
        letter, alter = spell(piece.pitch % 12, fifths)
        pitch = _sub(note, "pitch")
        _sub(pitch, "step", letter)
        if alter:
            _sub(pitch, "alter", alter)
        _sub(pitch, "octave", (piece.pitch - alter) // 12 - 1)
    _sub(note, "duration", piece.length)
    if piece.tie_stop:
        _sub(note, "tie", type="stop")
    if piece.tie_start:
        _sub(note, "tie", type="start")
    _sub(note, "voice", 1)
    if not whole_bar_rest:
        note_type, dotted = VALUES[piece.length]
        _sub(note, "type", note_type)
        if dotted:
            _sub(note, "dot")
    if piece.tie_stop or piece.tie_start:
        notations = _sub(note, "notations")
        if piece.tie_stop:
            _sub(notations, "tied", type="stop")
        if piece.tie_start:
            _sub(notations, "tied", type="start")


def _words(parent: ET.Element, text: str, **style: str) -> None:
    d = _sub(parent, "direction", placement="above")
    _sub(_sub(d, "direction-type"), "words", text, **style)


def _measure(part: ET.Element, number: int, m: Measure, sheet: LeadSheet) -> None:
    el = _sub(part, "measure", number=str(number))
    if number == 1:
        attrs = _sub(el, "attributes")
        _sub(attrs, "divisions", DIVISIONS)
        key = _sub(attrs, "key")
        _sub(key, "fifths", sheet.fifths)
        _sub(key, "mode", sheet.mode)
        time = _sub(attrs, "time")
        _sub(time, "beats", 4)
        _sub(time, "beat-type", 4)
        clef = _sub(attrs, "clef")
        _sub(clef, "sign", "G")
        _sub(clef, "line", 2)
        if sheet.bpm:
            d = _sub(el, "direction", placement="above")
            metronome = _sub(_sub(d, "direction-type"), "metronome")
            _sub(metronome, "beat-unit", "quarter")
            _sub(metronome, "per-minute", int(sheet.bpm))
            _sub(d, "sound", tempo=str(int(sheet.bpm)))
    elif m.new_system:
        _sub(el, "print", **{"new-system": "yes"})
    if m.repeat_start:
        bl = _sub(el, "barline", location="left")
        _sub(bl, "bar-style", "heavy-light")
        _sub(bl, "repeat", direction="forward")
    if m.label:
        d = _sub(el, "direction", placement="above")
        _sub(_sub(d, "direction-type"), "rehearsal", m.label)
    if m.repeat_end and m.times > 2:
        _words(el, f"{m.times}x", **{"font-weight": "bold"})
    starts, pos = {}, 0
    for beats, chord in m.spans:
        starts[pos] = chord
        pos += beats * STEPS_PER_BEAT
    events = m.notes or tuple(
        NoteEv(start, beats * STEPS_PER_BEAT)
        for start, (beats, _) in zip(starts, m.spans, strict=True)
    )
    pieces = notate(events, set(starts) - {0})
    for piece in pieces:
        if piece.start in starts:
            _harmony(el, starts.pop(piece.start), sheet.fifths)
        whole_rest = piece.pitch is None and piece.length == STEPS_PER_BAR
        _note(el, piece, sheet.fifths, whole_bar_rest=whole_rest)
    if m.repeat_end:
        bl = _sub(el, "barline", location="right")
        _sub(bl, "bar-style", "light-heavy")
        _sub(bl, "repeat", direction="backward", times=str(m.times))


def to_musicxml(sheet: LeadSheet) -> str:
    score = ET.Element("score-partwise", version="4.0")
    _sub(_sub(score, "work"), "work-title", sheet.title)
    ident = _sub(score, "identification")
    if sheet.artist:
        _sub(ident, "creator", sheet.artist, type="composer")
    _sub(_sub(ident, "encoding"), "software", "Set Pronto")
    credit = _sub(score, "credit", page="1")
    _sub(credit, "credit-type", "title")
    _sub(credit, "credit-words", sheet.title, justify="center", valign="top", **{"font-size": "24"})
    if sheet.artist:
        credit = _sub(score, "credit", page="1")
        _sub(credit, "credit-type", "composer")
        _sub(credit, "credit-words", sheet.artist, justify="right", valign="top")
    part_list = _sub(score, "part-list")
    score_part = _sub(part_list, "score-part", id="P1")
    _sub(score_part, "part-name", "Lead", **{"print-object": "no"})
    part = _sub(score, "part", id="P1")
    measures = sheet.measures or [Measure(spans=[(4, None)])]
    for i, m in enumerate(measures, start=1):
        _measure(part, i, m, sheet)
    last = part[-1]
    if last.find("barline[@location='right']") is None:
        bl = _sub(last, "barline", location="right")
        _sub(bl, "bar-style", "light-heavy")
    ET.indent(score, space="  ")
    body = ET.tostring(score, encoding="unicode")
    return f'<?xml version="1.0" encoding="UTF-8"?>\n{DOCTYPE}\n{body}\n'
