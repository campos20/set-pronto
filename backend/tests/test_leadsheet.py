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
    for m in measures:
        assert sum(int(n.findtext("duration")) for n in m.iter("note")) == 16  # sixteenths
    assert measures[0].find("barline[@location='left']/repeat").get("direction") == "forward"
    assert measures[-1].find("barline/repeat").get("direction") == "backward"
    assert measures[0].findtext("direction/direction-type/rehearsal") == "A"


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


# ---- solos -----------------------------------------------------------------------------------

from set_pronto.leadsheet.basicpitch import model_frames_to_time, notes_from_activations  # noqa: E402
from set_pronto.leadsheet.musicxml import Piece, notate  # noqa: E402
from set_pronto.leadsheet.sheet import NoteEv  # noqa: E402


def test_basicpitch_notes_from_activations():
    frames = np.zeros((200, 88))
    onsets = np.zeros((200, 88))
    frames[20:60, 74 - 21] = 0.9  # D5 for 40 frames
    onsets[20, 74 - 21] = 0.95
    frames[80:85, 76 - 21] = 0.9  # too short (5 frames < 11)
    onsets[80, 76 - 21] = 0.95
    events = notes_from_activations(frames, onsets)
    assert [(s, e, p) for s, e, p, _ in events] == [(20, 60, 74)]
    times = model_frames_to_time(400)
    assert times[86] == pytest.approx(1.0, abs=0.01)
    assert times[200] > times[171]  # monotonic across the window joins


def test_melody_line_prefers_louder_notes():
    notes = [
        (1.0, 1.5, 74, 0.8),  # melody
        (1.0, 1.5, 86, 0.4),  # its octave harmonic (quieter)
        (0.5, 3.0, 57, 0.5),  # sustained accompaniment under the melody
        (1.5, 2.0, 78, 0.85),
        (2.0, 2.2, 90, 0.1),  # too quiet
    ]
    assert [n[2] for n in sheet.melody_line(notes)] == [74, 78]


def test_melody_line_trims_overlaps():
    line = sheet.melody_line([(0.0, 1.2, 60, 0.8), (1.0, 2.0, 62, 0.8)])
    assert line[0][1] == pytest.approx(1.0)


def _solo_bars(n=2, step=0.5):
    return [Bar(i * 4 * step, (i + 1) * 4 * step, [(4, D)]) for i in range(n)]


def test_attach_solos_quantizes_and_ties_across_bars():
    bars = _solo_bars(3)  # 2 s bars, a sixteenth is 0.125 s
    notes = [
        (0.02, 0.49, 74, 0.8),  # beat 1, a quarter (onset a bit late)
        (0.75, 1.0, 78, 0.8),  # "and" of beat 2, an eighth
        (1.5, 2.5, 76, 0.8),  # beat 4 to beat 1 of the next bar: tied
        (4.0, 4.5, 74, 0.8),  # bar 3 is not marked
    ]
    out = sheet.attach_solos(bars, [(0.0, 4.0)], notes)
    assert out[0].notes == (
        NoteEv(0, 4, 74),
        NoteEv(4, 2),
        NoteEv(6, 2, 78),
        NoteEv(8, 4),
        NoteEv(12, 4, 76, tie_start=True),
    )
    assert out[1].notes == (NoteEv(0, 4, 76, tie_stop=True), NoteEv(4, 12))
    assert out[2].notes is None


def test_attach_solos_follows_tempo_drift():
    # The second bar is slower (beats 0.6 s apart): its beat 3 is at 2.0 + 1.2 s.
    bars = [
        Bar(0, 2.0, [(4, D)], (0, 0.5, 1.0, 1.5, 2.0)),
        Bar(2.0, 4.4, [(4, D)], (2.0, 2.6, 3.2, 3.8, 4.4)),
    ]
    out = sheet.attach_solos(bars, [(2.0, 4.4)], [(3.2, 3.8, 74, 0.8)])
    assert out[1].notes == (NoteEv(0, 8), NoteEv(8, 4, 74), NoteEv(12, 4))


def test_readable_octave():
    bars = sheet.attach_solos(_solo_bars(1), [(0, 2)], [(0, 0.5, 45, 0.8), (0.5, 1, 47, 0.8)])
    assert sheet.readable_octave(bars) == 12  # a low line moves up onto the staff
    bass = sheet.attach_solos(_solo_bars(1), [(0, 2)], [(0, 0.5, 33, 0.8), (0.5, 1, 35, 0.8)])
    assert sheet.readable_octave(bass) == 24
    keys = sheet.attach_solos(_solo_bars(1), [(0, 2)], [(0, 0.5, 74, 0.8), (0.5, 1, 78, 0.8)])
    assert sheet.readable_octave(keys) == 0
    assert sheet.readable_octave(_solo_bars(1)) == 0


def test_notate_values_and_ties():
    # dotted quarter on beat 1, eighth, then a note across the middle of the bar
    pieces = notate((NoteEv(0, 6, 74), NoteEv(6, 2, 76), NoteEv(8, 8, 78)), set())
    assert [(p.start, p.length) for p in pieces] == [(0, 6), (6, 2), (8, 8)]
    syncopated = notate((NoteEv(0, 2), NoteEv(2, 8, 74), NoteEv(10, 6)), set())
    assert [(p.start, p.length, p.tie_start, p.tie_stop) for p in syncopated if p.pitch] == [
        (2, 2, True, False),
        (4, 4, True, True),
        (8, 2, False, True),
    ]
    rests = [(p.start, p.length) for p in syncopated if p.pitch is None]
    assert rests == [(0, 2), (10, 2), (12, 4)]


def test_notate_breaks_at_chord_changes_and_keeps_bar_ties():
    pieces = notate((NoteEv(0, 16, 74, tie_stop=True, tie_start=True),), {8})
    assert pieces == [
        Piece(0, 8, 74, tie_start=True, tie_stop=True),
        Piece(8, 8, 74, tie_start=True, tie_stop=True),
    ]
    assert notate((NoteEv(0, 16),), set()) == [Piece(0, 16, None)]
    assert notate((NoteEv(0, 8), NoteEv(8, 8)), set()) == [Piece(0, 8, None), Piece(8, 8, None)]


def test_build_with_solo_writes_notes():
    chords = ["D:maj", "B:min", "G:maj", "A:maj"]
    segments = [(i * 2.0, i * 2.0 + 2, c) for i, c in enumerate(chords)]
    notes = [(0.0, 0.5, 74, 0.8), (0.5, 0.75, 78, 0.8), (0.75, 1.25, 76, 0.8), (1.25, 2.0, 74, 0.7)]
    lead = sheet.build(
        title="T", artist=None, beats=_grid(16), segments=segments, pitch_semitones=2,
        solo_regions=[(0.0, 2.0)], notes=notes,
    )  # fmt: skip
    first = lead.measures[0].notes
    assert [n.pitch for n in first] == [76, 80, 78, 76]  # two semitones up (E), same octave
    assert all(m.notes is None for m in lead.measures[1:])

    root = ET.fromstring(musicxml.to_musicxml(lead).split("\n", 2)[2])
    m1 = root.find("part/measure")
    assert root.findtext(".//divisions") == "4"
    written = [
        (n.findtext("pitch/step"), n.findtext("pitch/alter"), n.findtext("pitch/octave"),
         n.findtext("type"), n.find("dot") is not None)
        for n in m1.iter("note")
    ]  # fmt: skip
    assert written == [
        ("E", None, "5", "quarter", False),  # 0-0.5 s: beat 1
        ("G", "1", "5", "eighth", False),  # 0.5-0.75 s
        ("F", "1", "5", "eighth", False),  # 0.75-1.25 s crosses the middle of the bar: tied
        ("F", "1", "5", "eighth", False),
        ("E", None, "5", "eighth", False),  # 1.25-2 s: off the beat, then beat 4
        ("E", None, "5", "quarter", False),
    ]
    ties = [n.find("tie") is not None for n in m1.iter("note")]
    assert ties == [False, False, True, True, True, True]
    assert sum(int(n.findtext("duration")) for n in m1.iter("note")) == 16
    assert m1.find("harmony/root/root-step").text == "E"


def test_transcribe_solos_offsets_filters_and_caches(tmp_path, monkeypatch):
    """Each region is cut with padding, notes come back in source time, only those starting inside
    the region are kept, and a second run reads the cache instead of the model."""
    from types import SimpleNamespace

    from set_pronto.core.paths import AppPaths
    from set_pronto.jobs.handlers import analyze
    from set_pronto.jobs.handlers import leadsheet as handler
    from set_pronto.leadsheet import basicpitch
    from set_pronto.separation.registry import load_registry

    paths = AppPaths(library=tmp_path / "lib", cache=tmp_path / "c", logs=tmp_path / "l")
    model = load_registry().notes_model()
    paths.models.mkdir(parents=True)
    with open(paths.models / model.files[0].name, "wb") as fh:
        fh.truncate(model.files[0].size)
    audio = tmp_path / "stem.wav"
    audio.write_bytes(b"x")
    sr = basicpitch.SAMPLE_RATE
    monkeypatch.setattr(analyze, "decode_mono_at", lambda path, rate: np.zeros(10 * sr, np.float32))
    calls = []

    def fake_transcribe(samples, model_path, progress=None):
        calls.append(len(samples) / sr)
        # Relative to the cut: one note in the padding, one inside, one after the region.
        return [(0.1, 0.4, 60, 0.5), (0.6, 1.0, 62, 0.7), (2.6, 2.9, 64, 0.7)]

    monkeypatch.setattr(basicpitch, "transcribe", fake_transcribe)
    ctx = SimpleNamespace(paths=paths)
    solos = {
        "model_id": model.id,
        "stem": "other",
        "audio_path": str(audio),
        "audio_id": "stems/k/other.wav",
        "regions": [[2.0, 4.0]],
    }
    notes = handler.transcribe_solos(ctx, "sha", solos, lambda f: None)
    assert calls == [pytest.approx(3.0)]  # 1.5 .. 4.5 s
    assert notes == [(2.1, 2.5, 62, 0.7)]
    assert handler.transcribe_solos(ctx, "sha", solos, lambda f: None) == notes
    assert len(calls) == 1  # cached
