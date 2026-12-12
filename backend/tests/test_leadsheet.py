"""Lead sheets: chord decoding, bars, key, spelling, sections and MusicXML (no model weights)."""

import xml.etree.ElementTree as ET

import numpy as np
import pytest

from set_pronto.leadsheet import chordnet, musicxml, sheet
from set_pronto.leadsheet.sheet import Bar, Chord

D, BM, G, A, EM, A7 = (Chord.parse(x) for x in ("D:maj", "B:min", "G:maj", "A:maj", "E:min", "A:7"))


# ---- chordnet: vocabulary and HMM ------------------------------------------------------------


def test_chord_array_layout():
    assert chordnet.chord_array("C:maj") == (1, 0, 0, 0, 0, 0)
    assert chordnet.chord_array("C:min") == (13, 0, 0, 0, 0, 0)
    assert chordnet.chord_array("C:7") == (1, 0, 2, 0, 0, 0)
    assert chordnet.chord_array("C:maj/3") == (1, 4, 0, 0, 0, 0)  # E in the bass
    assert chordnet.chord_array("C:sus4(b7)") == (25, 0, 2, 0, 0, 0)
    assert chordnet.chord_array("N") == (0, -1, -2, -2, -2, -2)


def test_vocabulary_covers_all_keys():
    vocab = chordnet.chord_vocabulary()
    labels = [name for _, name in vocab]
    assert labels[0] == "N"
    assert {"D:maj", "B:min", "F#:min", "A:7", "Bb:maj7", "E:hdim7"} <= set(labels)
    assert len(labels) == 1 + 25 * 12


def _probs_for(labels_per_frame):
    """Network-like outputs that put almost all probability on the given chords."""
    n = len(labels_per_frame)
    sizes = (73, 13, 4, 4, 3, 3)
    probs = [np.full((n, s), 1e-4) for s in sizes]
    for t, label in enumerate(labels_per_frame):
        array = chordnet.chord_array(label)
        probs[0][t, array[0]] = 1
        probs[1][t, array[1] + 1] = 1
        for i in range(4):
            probs[i + 2][t, max(array[i + 2], 0)] = 1
    return [p / p.sum(axis=1, keepdims=True) for p in probs]


def _decode(frames, beats=None):
    """Segments without the one-frame 'N' the HMM always starts with (as in the original)."""
    segments = chordnet.decode(_probs_for(frames), beats)
    assert segments[0][2] == "N" and segments[0][1] == pytest.approx(chordnet.FRAME_S)
    return segments[1:]


def test_decode_segments():
    segments = _decode(["D:maj"] * 50 + ["B:min"] * 50 + ["A:7"] * 30)
    assert [s[2] for s in segments] == ["D:maj", "B:min", "A:7"]
    assert segments[1][0] == pytest.approx(50 * chordnet.FRAME_S)


def test_decode_changes_only_on_beats():
    frames = ["D:maj"] * 50 + ["G:maj"] * 50
    beat_frames = [1, 40, 60, 80]
    segments = _decode(frames, [f * chordnet.FRAME_S for f in beat_frames])
    assert [s[2] for s in segments] == ["D:maj", "G:maj"]
    assert round(segments[1][0] / chordnet.FRAME_S) in (40, 60)


def test_decode_ignores_one_frame_blips():
    frames = ["D:maj"] * 40 + ["E:min"] + ["D:maj"] * 40
    assert [s[2] for s in _decode(frames)] == ["D:maj"]


# ---- chords and spelling ---------------------------------------------------------------------


def test_parse_and_transpose():
    assert Chord.parse("N") is None
    assert Chord.parse("F#:min") == Chord(6, "min")
    assert Chord.parse("C:maj/3") == Chord(0, "maj", 4)
    assert Chord.parse("C:maj/3").transposed(2) == Chord(2, "maj", 6)
    assert Chord.parse("Bb:maj7").transposed(-11) == Chord(11, "maj7")


@pytest.mark.parametrize(
    ("label", "fifths", "name"),
    [
        ("D:maj", 2, "D"),
        ("F#:min", 2, "F#m"),
        ("Bb:maj", 2, "Bb"),  # b6 in D
        ("C:maj", 2, "C"),  # b7 in D
        ("G#:dim", 2, "G#dim"),  # #4 in D
        ("Bb:7", -1, "Bb7"),
        ("Eb:maj", -1, "Eb"),  # b7 in F
        ("C#:min", 0, "C#m"),  # #1 in C (sharp side)
        ("C#:maj", -1, "Db"),  # b6 in F
        ("F#:maj", 6, "F#"),
        ("A:hdim7", 0, "Am7(b5)"),
        ("C:sus4(b7)", 0, "C7sus4"),
        ("D:maj/3", 2, "D/F#"),
        ("N", 0, "N.C."),
    ],
)
def test_chord_names(label, fifths, name):
    assert sheet.chord_name(Chord.parse(label), fifths) == name


def test_key_names():
    assert sheet.key_name(2, "major") == "D"
    assert sheet.key_name(2, "minor") == "Bm"
    assert sheet.key_name(-3, "major") == "Eb"
    assert sheet.key_name(0, "minor") == "Am"


# ---- bars ------------------------------------------------------------------------------------


def _grid(n, step=0.5, start=0.0):
    return [start + i * step for i in range(n)]


def test_downbeat_phase_follows_chord_changes():
    chords = ["N"] + ["D:maj"] * 4 + ["G:maj"] * 4 + ["A:maj"] * 4
    assert sheet.downbeat_phase(chords) == 1


def test_downbeat_phase_in_three():
    chords = ["N", "N"] + ["D:maj"] * 3 + ["G:maj"] * 3 + ["A:maj"] * 3
    assert sheet.downbeat_phase(chords, 3) == 2


def _per_beat(bar_chords, per_bar, pickup=0):
    return ["N"] * pickup + [c for c in bar_chords for _ in range(per_bar)]


WALTZ = ["D:maj", "G:maj", "A:maj", "D:maj", "B:min", "G:maj", "A:7", "D:maj"] * 2


def test_detect_meter_auto():
    assert sheet.detect_meter(_per_beat(WALTZ, 3, pickup=1), 0.5) == sheet.THREE_FOUR
    assert sheet.detect_meter(_per_beat(WALTZ, 4, pickup=1), 0.5) == sheet.FOUR_FOUR
    # Two chords per 4/4 bar still reads as 4/4, and so does a song with too few changes.
    assert sheet.detect_meter(_per_beat(WALTZ, 2), 0.5) == sheet.FOUR_FOUR
    assert sheet.detect_meter(_per_beat(["D:maj", "G:maj", "D:maj"], 3), 0.5) == sheet.FOUR_FOUR


def test_detect_meter_forced():
    chords = _per_beat(WALTZ, 3)
    assert sheet.detect_meter(chords, 0.5, "4/4") == sheet.FOUR_FOUR
    assert sheet.detect_meter(chords, 0.5, "3/4") == sheet.THREE_FOUR


def test_detect_meter_six_eight_picks_the_grouping():
    # The tracker found eighths (0.33 s): 6 per bar.
    assert sheet.detect_meter(_per_beat(WALTZ, 6), 0.33, "6/8") == sheet.Meter(6, 8, 6)
    # It found dotted quarters (1 s): 2 per bar.
    assert sheet.detect_meter(_per_beat(WALTZ, 2), 1.0, "6/8") == sheet.Meter(6, 8, 2)
    # It found quarters (0.67 s): changes every 3 beats fit only bars of 3.
    assert sheet.detect_meter(_per_beat(WALTZ, 3), 0.67, "6/8") == sheet.Meter(6, 8, 3)


def test_meter_lengths():
    assert (sheet.FOUR_FOUR.bar_eighths, sheet.FOUR_FOUR.unit_eighths) == (8, 2)
    assert (sheet.THREE_FOUR.bar_eighths, sheet.THREE_FOUR.pulse_eighths) == (6, 2)
    six = sheet.Meter(6, 8, 2)
    assert (six.name, six.bar_eighths, six.unit_eighths, six.pulse_eighths) == ("6/8", 6, 3, 3)


def test_make_bars_in_three():
    segments = [(i * 1.5, i * 1.5 + 1.5, c) for i, c in enumerate(["D:maj", "G:maj", "A:maj"])]
    bars = sheet.make_bars(_grid(9), segments, sheet.THREE_FOUR)
    assert [b.spans for b in bars] == [[(3, D)], [(3, G)], [(3, A)]]
    assert bars[1].start_s == pytest.approx(1.5)


def test_extend_beats_fills_start_and_end():
    beats = sheet.extend_beats([1.0, 1.5, 2.0, 2.5], end_s=4.0)
    assert beats == pytest.approx([0.0, 0.5, 1.0, 1.5, 2.0, 2.5, 3.0, 3.5])


def test_make_bars_with_late_first_beat():
    # 2 s bars (120 BPM): D, G, A, D; the tracker only found beats from the second beat on.
    segments = [(0, 2, "D:maj"), (2, 4, "G:maj"), (4, 6, "A:maj"), (6, 8, "D:maj")]
    bars = sheet.make_bars(_grid(15, start=0.5), segments)
    assert [b.spans for b in bars] == [[(4, D)], [(4, G)], [(4, A)], [(4, D)]]
    assert bars[0].start_s == pytest.approx(0.0)


def test_bar_with_two_chords():
    segments = [(0, 2, "D:maj"), (2, 3, "B:min"), (3, 4, "G:maj")]
    bars = sheet.make_bars(_grid(8), segments)
    assert bars[1].spans == [(2, BM), (2, G)]


def test_keep_edited_transpose_trim():
    bars = [Bar(i * 2.0, i * 2.0 + 2, [(4, c)]) for i, c in enumerate([None, D, G, A, None])]
    kept = sheet.keep_edited(bars, [(0, 4.0), (6.0, 10.0)])  # the G bar (4-6 s) was cut
    assert [b.spans[0][1] for b in kept] == [None, D, A, None]
    up = sheet.transpose_bars(bars, 2)
    assert up[1].spans == [(4, Chord(4, "maj"))]
    assert [b.spans[0][1] for b in sheet.trim_silence(bars)] == [D, G, A]


def test_tempo():
    assert sheet.tempo_bpm(_grid(9, step=0.6)) == pytest.approx(100)
    assert sheet.tempo_bpm([1.0]) is None


# ---- key -------------------------------------------------------------------------------------


def _bars(*chords):
    return [Bar(0, 2, [(4, c)]) for c in chords]


def test_detect_key_major():
    assert sheet.detect_key(_bars(D, BM, G, A, D, BM, EM, A7, D)) == (2, "major")


def test_detect_key_minor():
    am, f, c, g, e = (Chord.parse(x) for x in ("A:min", "F:maj", "C:maj", "G:maj", "E:maj"))
    assert sheet.detect_key(_bars(am, f, c, g, am, f, e, am)) == (0, "minor")


def test_detect_key_flat_side():
    bb, eb, f, gm = (Chord.parse(x) for x in ("Bb:maj", "Eb:maj", "F:7", "G:min"))
    assert sheet.detect_key(_bars(bb, eb, f, gm, eb, f, bb)) == (-2, "major")


def test_detect_key_without_chords():
    assert sheet.detect_key(_bars(None, None)) == (0, "major")


# ---- sections --------------------------------------------------------------------------------


def _blocks(chords):
    return [(b.start, b.length, b.times) for b in sheet.find_blocks(_bars(*chords))]


def test_repeat_of_four_bars():
    assert _blocks([D, BM, G, A] * 3 + [EM, A7, D, D]) == [(0, 4, 3), (12, 4, 1)]


def test_repeat_of_eight_bars_after_intro():
    verse = [D, D, BM, BM, G, G, A, A]
    assert _blocks([EM, EM] + verse * 2) == [(0, 2, 1), (2, 8, 2)]


def test_no_repeats():
    assert _blocks([D, BM, G, A, EM, A7]) == [(0, 4, 1), (4, 2, 1)]


def test_labels_for_returning_phrases():
    verse, chorus = [D, BM, G, A], [G, A, D, D]
    bars = _bars(*(verse * 2 + chorus + verse + [EM, EM, EM, EM]))
    blocks = sheet.find_blocks(bars)
    assert sheet.label_blocks(bars, blocks) == ["A", None, "A", None]


def test_measures_marks():
    verse, chorus = [D, BM, G, A], [G, A, D, D]
    measures = sheet.measures_from(_bars(*(verse * 3 + chorus)))
    assert len(measures) == 8
    assert measures[0].label == "A" and measures[0].repeat_start
    assert measures[3].repeat_end and measures[3].times == 3
    assert measures[4].new_system and measures[4].label is None


# ---- MusicXML --------------------------------------------------------------------------------


def _sheet():
    measures = sheet.measures_from(
        [
            Bar(0, 2, [(4, D)]),
            Bar(2, 4, [(2, BM), (2, Chord.parse("D:maj/3"))]),
            Bar(4, 6, [(3, Chord.parse("C:sus4(b7)")), (1, None)]),
            Bar(6, 8, [(4, A7)]),
        ]
        * 2
    )
    return sheet.LeadSheet(title="Minha <Música>", artist="Banda & Cia", fifths=2, mode="major",
                           bpm=100, measures=measures)  # fmt: skip


def test_musicxml_structure():
    root = ET.fromstring(musicxml.to_musicxml(_sheet()).split("\n", 2)[2])
    assert root.findtext("work/work-title") == "Minha <Música>"
    assert root.findtext("identification/creator") == "Banda & Cia"
    measures = root.findall("part/measure")
    assert len(measures) == 4  # the 4 bars are played twice: one repeat
    assert root.findtext(".//key/fifths") == "2"
    assert root.findtext(".//metronome/per-minute") == "100"
    assert root.findtext(".//divisions") == "2"
    assert (root.findtext(".//time/beats"), root.findtext(".//time/beat-type")) == ("4", "4")
    for m in measures:
        assert sum(int(n.findtext("duration")) for n in m.iter("note")) == 8
    assert measures[0].find("barline[@location='left']/repeat").get("direction") == "forward"
    assert measures[-1].find("barline/repeat").get("direction") == "backward"
    assert measures[0].findtext("direction/direction-type/rehearsal") == "A"


def test_musicxml_title_is_at_the_top_of_the_page():
    """MuseScore places credits by page coordinates (y from the bottom): without a page layout and
    a default-y, the title ends up in a frame after the last system."""
    root = ET.fromstring(musicxml.to_musicxml(_sheet()).split("\n", 2)[2])
    order = [el.tag for el in root]
    assert order.index("defaults") < order.index("credit") < order.index("part-list")
    height = float(root.findtext("defaults/page-layout/page-height"))
    credits = {c.findtext("credit-type"): c.find("credit-words") for c in root.iter("credit")}
    assert credits["title"].text == "Minha <Música>" and credits["composer"].text == "Banda & Cia"
    for words in credits.values():
        assert float(words.get("default-y")) > 0.85 * height


def test_musicxml_chord_symbols():
    root = ET.fromstring(musicxml.to_musicxml(_sheet()).split("\n", 2)[2])
    harmonies = root.findall(".//harmony")
    kinds = [(h.findtext("root/root-step"), h.findtext("root/root-alter"), h.findtext("kind"))
             for h in harmonies]  # fmt: skip
    assert kinds[:4] == [
        ("D", None, "major"),
        ("B", None, "minor"),
        ("D", None, "major"),
        ("C", None, "suspended-fourth"),
    ]
    slash = harmonies[2]
    assert (slash.findtext("bass/bass-step"), slash.findtext("bass/bass-alter")) == ("F", "1")
    assert harmonies[3].findtext("degree/degree-alter") == "-1"
    assert harmonies[3].find("kind").get("text") == "7sus4"
    assert harmonies[4].findtext("kind") == "none"  # N.C.
    assert harmonies[5].find("kind").get("text") == "7"


def _xml(lead):
    return ET.fromstring(musicxml.to_musicxml(lead).split("\n", 2)[2])


def test_musicxml_three_four():
    measures = [sheet.Measure([(3, D)]), sheet.Measure([(2, G), (1, A)])]
    root = _xml(sheet.LeadSheet("x", None, 2, "major", 90, measures, sheet.THREE_FOUR))
    assert (root.findtext(".//time/beats"), root.findtext(".//time/beat-type")) == ("3", "4")
    bars = root.findall("part/measure")
    assert [int(n.findtext("duration")) for n in bars[0].iter("note")] == [6]
    assert bars[0].find("note/rest").get("measure") == "yes"
    notes = [(n.findtext("type"), n.find("dot") is not None) for n in bars[1].iter("note")]
    assert notes == [("half", False), ("quarter", False)]
    assert root.find(".//metronome/beat-unit-dot") is None


def test_musicxml_six_eight():
    # Tracked eighths: a chord for 4 eighths becomes a dotted quarter + an eighth rest.
    meter = sheet.Meter(6, 8, 6)
    measures = [sheet.Measure([(6, D)]), sheet.Measure([(4, G), (2, A)])]
    root = _xml(sheet.LeadSheet("x", None, 2, "major", 60, measures, meter))
    assert (root.findtext(".//time/beats"), root.findtext(".//time/beat-type")) == ("6", "8")
    assert root.find(".//metronome/beat-unit-dot") is not None
    assert root.findtext(".//metronome/per-minute") == "60"
    assert root.find(".//sound").get("tempo") == "90"  # quarter notes per minute
    bars = root.findall("part/measure")
    for m in bars:
        assert sum(int(n.findtext("duration")) for n in m.iter("note")) == 6
    notes = [(n.findtext("type"), n.find("dot") is not None) for n in bars[1].iter("note")]
    assert notes == [("quarter", True), ("eighth", False), ("quarter", False)]
    assert len(bars[1].findall("harmony")) == 2


def test_rest_pieces():
    assert musicxml.rest_pieces(5, sheet.FOUR_FOUR) == [4, 1]
    assert musicxml.rest_pieces(5, sheet.Meter(6, 8, 6)) == [3, 2]
    assert musicxml.rest_pieces(7, sheet.FOUR_FOUR) == [6, 1]


def test_musicxml_empty_sheet_is_valid():
    root = ET.fromstring(
        musicxml.to_musicxml(sheet.LeadSheet("x", None, 0, "major", None)).split("\n", 2)[2]
    )
    assert len(root.findall("part/measure")) == 1


def test_build_end_to_end():
    # Verse D Bm G A twice, chorus G A D D; 120 BPM, beats from 0.5 s.
    chords = ["D:maj", "B:min", "G:maj", "A:maj"] * 2 + ["G:maj", "A:maj", "D:maj", "D:maj"]
    segments = [(i * 2.0, i * 2.0 + 2, c) for i, c in enumerate(chords)]
    lead = sheet.build(
        title="T", artist=None, beats=_grid(47, start=0.5), segments=segments,
        pitch_semitones=-2, tempo_ratio=1.1,
    )  # fmt: skip
    assert (lead.fifths, lead.mode, lead.bpm) == (0, "major", 132)  # D down 2 = C; 120 x 1.1
    names = [sheet.chord_name(m.spans[0][1], lead.fifths) for m in lead.measures]
    assert names == ["C", "Am", "F", "G", "F", "G", "C", "C"]
    assert lead.measures[0].repeat_start and lead.measures[3].times == 2


def test_build_in_three_four():
    # A waltz at 120 BPM: one chord per 3-beat bar; the tracker starts on beat 2.
    segments = [(i * 1.5, i * 1.5 + 1.5, c) for i, c in enumerate(WALTZ)]
    lead = sheet.build(title="T", artist=None, beats=_grid(47, start=0.5), segments=segments)
    assert lead.meter == sheet.THREE_FOUR and lead.bpm == 120
    assert all(sum(n for n, _ in m.spans) == 3 for m in lead.measures)
    assert sheet.chord_name(lead.measures[0].spans[0][1], lead.fifths) == "D"


def test_build_six_eight_bpm_in_dotted_quarters():
    # Tracked eighths at 180 BPM = 60 dotted quarters per minute.
    segments = [(i * 2.0, i * 2.0 + 2, c) for i, c in enumerate(WALTZ)]
    lead = sheet.build(
        title="T", artist=None, beats=_grid(96, step=1 / 3), segments=segments,
        time_signature="6/8",
    )  # fmt: skip
    assert lead.meter == sheet.Meter(6, 8, 6) and lead.bpm == 60


def test_corrected_key_is_written_and_transposed():
    segments = [
        (i * 2.0, i * 2.0 + 2, c) for i, c in enumerate(["C:maj", "F:maj", "G:maj", "C:maj"])
    ]
    beats = _grid(16)

    def key(**kwargs):
        lead = sheet.build(title="T", artist=None, beats=beats, segments=segments, **kwargs)
        return sheet.key_name(lead.fifths, lead.mode), lead.fifths

    assert key() == ("C", 0)
    assert key(key=(9, "minor")) == ("Am", 0)
    assert key(key=(9, "minor"), pitch_semitones=2) == ("Bm", 2)
    assert key(key=(7, "major"), pitch_semitones=-2) == ("F", -1)
