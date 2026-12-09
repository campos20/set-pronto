"""Write a LeadSheet as MusicXML 4.0 (opens in MuseScore, Finale, Sibelius, Dorico, ...).

One treble-clef part with a chord symbol where each chord starts and rests for the beats it
lasts (the musician fills in the notes they play). Section letters are rehearsal marks; repeats
are repeat barlines ("3x" above the bar when played more than twice).
"""

from __future__ import annotations

import xml.etree.ElementTree as ET

from .sheet import QUALITIES, Chord, LeadSheet, Measure, spell

DOCTYPE = (
    '<!DOCTYPE score-partwise PUBLIC "-//Recordare//DTD MusicXML 4.0 Partwise//EN" '
    '"http://www.musicxml.org/dtds/partwise.dtd">'
)
DIVISIONS = 1  # one division per quarter note: a beat in 4/4
# Rest length in beats -> (note type, dotted)
REST_TYPES = {1: ("quarter", False), 2: ("half", False), 3: ("half", True), 4: ("whole", False)}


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


def _rest(parent: ET.Element, beats: int, whole_bar: bool) -> None:
    note = _sub(parent, "note")
    if whole_bar:
        _sub(note, "rest", measure="yes")
    else:
        _sub(note, "rest")
    _sub(note, "duration", beats * DIVISIONS)
    _sub(note, "voice", 1)
    note_type, dotted = REST_TYPES[beats]
    if not whole_bar:
        _sub(note, "type", note_type)
        if dotted:
            _sub(note, "dot")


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
    whole = len(m.spans) == 1
    for beats, chord in m.spans:
        _harmony(el, chord, sheet.fifths)
        _rest(el, beats, whole)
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
