"""Write a LeadSheet as MusicXML 4.0 (opens in MuseScore, Finale, Sibelius, Dorico, ...).

One treble-clef part with a chord symbol where each chord starts and rests for the beats it
lasts (the musician fills in the notes they play). Section letters are rehearsal marks; repeats
are repeat barlines ("3x" above the bar when played more than twice).
"""

from __future__ import annotations

import xml.etree.ElementTree as ET

from .sheet import QUALITIES, Chord, LeadSheet, Measure, Meter, spell

DOCTYPE = (
    '<!DOCTYPE score-partwise PUBLIC "-//Recordare//DTD MusicXML 4.0 Partwise//EN" '
    '"http://www.musicxml.org/dtds/partwise.dtd">'
)
DIVISIONS = 2  # divisions per quarter note: one division is an eighth
# Rest length in eighths -> (note type, dotted)
REST_TYPES = {
    1: ("eighth", False),
    2: ("quarter", False),
    3: ("quarter", True),
    4: ("half", False),
    6: ("half", True),
    8: ("whole", False),
}
# Rest lengths that read well in each kind of meter (compound meters group eighths in threes).
SIMPLE_RESTS = (8, 6, 4, 3, 2, 1)
COMPOUND_RESTS = (6, 3, 2, 1)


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


def rest_pieces(eighths: int, meter: Meter) -> list[int]:
    """Split a rest into lengths (in eighths) that can each be written as one rest."""
    sizes = COMPOUND_RESTS if meter.pulse_eighths == 3 else SIMPLE_RESTS
    out = []
    while eighths > 0:
        size = next(s for s in sizes if s <= eighths)
        out.append(size)
        eighths -= size
    return out


def _rest(parent: ET.Element, eighths: int, whole_bar: bool) -> None:
    note = _sub(parent, "note")
    if whole_bar:
        _sub(note, "rest", measure="yes")
    else:
        _sub(note, "rest")
    _sub(note, "duration", eighths * DIVISIONS // 2)
    _sub(note, "voice", 1)
    if not whole_bar:
        note_type, dotted = REST_TYPES[eighths]
        _sub(note, "type", note_type)
        if dotted:
            _sub(note, "dot")


def _words(parent: ET.Element, text: str, **style: str) -> None:
    d = _sub(parent, "direction", placement="above")
    _sub(_sub(d, "direction-type"), "words", text, **style)


def _measure(part: ET.Element, number: int, m: Measure, sheet: LeadSheet) -> None:
    meter = sheet.meter
    el = _sub(part, "measure", number=str(number))
    if number == 1:
        attrs = _sub(el, "attributes")
        _sub(attrs, "divisions", DIVISIONS)
        key = _sub(attrs, "key")
        _sub(key, "fifths", sheet.fifths)
        _sub(key, "mode", sheet.mode)
        time = _sub(attrs, "time")
        _sub(time, "beats", meter.beats)
        _sub(time, "beat-type", meter.beat_type)
        clef = _sub(attrs, "clef")
        _sub(clef, "sign", "G")
        _sub(clef, "line", 2)
        if sheet.bpm:
            d = _sub(el, "direction", placement="above")
            metronome = _sub(_sub(d, "direction-type"), "metronome")
            _sub(metronome, "beat-unit", "quarter")
            if meter.pulse_eighths == 3:
                _sub(metronome, "beat-unit-dot")
            _sub(metronome, "per-minute", int(sheet.bpm))
            # <sound tempo> is always in quarter notes per minute.
            quarters = sheet.bpm * meter.pulse_eighths / 2
            _sub(d, "sound", tempo=f"{quarters:g}")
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
        if whole:
            _rest(el, meter.bar_eighths, True)
            continue
        for piece in rest_pieces(beats * meter.unit_eighths, meter):
            _rest(el, piece, False)
    if m.repeat_end:
        bl = _sub(el, "barline", location="right")
        _sub(bl, "bar-style", "light-heavy")
        _sub(bl, "repeat", direction="backward", times=str(m.times))


# A4 in tenths of a staff space (7.05 mm per 40 tenths, MuseScore's default staff size).
MM_PER_40_TENTHS = 7.05
PAGE_HEIGHT = round(297 / MM_PER_40_TENTHS * 40)
PAGE_WIDTH = round(210 / MM_PER_40_TENTHS * 40)
PAGE_MARGIN = 85


def _defaults(score: ET.Element) -> None:
    defaults = _sub(score, "defaults")
    scaling = _sub(defaults, "scaling")
    _sub(scaling, "millimeters", f"{MM_PER_40_TENTHS}")
    _sub(scaling, "tenths", "40")
    layout = _sub(defaults, "page-layout")
    _sub(layout, "page-height", str(PAGE_HEIGHT))
    _sub(layout, "page-width", str(PAGE_WIDTH))
    margins = _sub(layout, "page-margins", type="both")
    for side in ("left", "right", "top", "bottom"):
        _sub(margins, f"{side}-margin", str(PAGE_MARGIN))


def _credit(score: ET.Element, kind: str, text: str, x: float, y: float, **attrs: str) -> None:
    credit = _sub(score, "credit", page="1")
    _sub(credit, "credit-type", kind)
    _sub(
        credit,
        "credit-words",
        text,
        **{"default-x": f"{x:g}", "default-y": f"{y:g}", "valign": "top", **attrs},
    )


def to_musicxml(sheet: LeadSheet) -> str:
    score = ET.Element("score-partwise", version="4.0")
    _sub(_sub(score, "work"), "work-title", sheet.title)
    ident = _sub(score, "identification")
    if sheet.artist:
        _sub(ident, "creator", sheet.artist, type="composer")
    _sub(_sub(ident, "encoding"), "software", "Set Pronto")
    _defaults(score)
    # Credits need page coordinates (y from the bottom of the page): without them MuseScore puts
    # the title in a frame after the last system instead of at the top.
    top = PAGE_HEIGHT - PAGE_MARGIN
    big = {"font-size": "24"}
    _credit(score, "title", sheet.title, PAGE_WIDTH / 2, top, justify="center", **big)
    if sheet.artist:
        right = PAGE_WIDTH - PAGE_MARGIN
        _credit(score, "composer", sheet.artist, right, top - 90, justify="right")
    part_list = _sub(score, "part-list")
    score_part = _sub(part_list, "score-part", id="P1")
    _sub(score_part, "part-name", "Lead", **{"print-object": "no"})
    part = _sub(score, "part", id="P1")
    measures = sheet.measures or [Measure(spans=[(sheet.meter.per_bar, None)])]
    for i, m in enumerate(measures, start=1):
        _measure(part, i, m, sheet)
    last = part[-1]
    if last.find("barline[@location='right']") is None:
        bl = _sub(last, "barline", location="right")
        _sub(bl, "bar-style", "light-heavy")
    ET.indent(score, space="  ")
    body = ET.tostring(score, encoding="unicode")
    return f'<?xml version="1.0" encoding="UTF-8"?>\n{DOCTYPE}\n{body}\n'
