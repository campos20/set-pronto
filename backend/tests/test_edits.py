import numpy as np
import pytest
from pydantic import ValidationError

from set_pronto.audio.edits import (
    JOIN_FADE_S,
    EditList,
    Segment,
    apply_edits,
    fade_curve,
    to_output_time,
    to_source_time,
)

SR = 1000  # 1 kHz keeps sample math readable


def ones(seconds, channels=2):
    return np.ones((int(seconds * SR), channels), dtype=np.float32)


def test_empty_list_is_the_untouched_song():
    audio = ones(3)
    out = apply_edits(audio, SR, EditList(), 1.0)
    np.testing.assert_array_equal(out, audio)  # no fades at the natural start/end


def test_trim_and_delete_region_keep_the_right_samples():
    ramp = np.arange(10 * SR, dtype=np.float32)[:, None].repeat(2, 1)
    edits = EditList(segments=[Segment(src_start=1, src_end=3), Segment(src_start=5, src_end=6)])
    out = apply_edits(ramp, SR, edits, 1.0)
    assert out.shape == (3 * SR, 2)
    j = int(JOIN_FADE_S * SR)
    # Interior samples are untouched; cut edges get the short anti-click fade.
    assert out[j, 0] == 1 * SR + j
    assert out[2 * SR + j, 0] == 5 * SR + j
    assert out[0, 0] < 1 * SR and out[2 * SR - 1, 0] < 3 * SR


def test_positions_are_source_time_scaled_by_tempo():
    # Audio already stretched to tempo 1.25 (shorter); a segment at 2..4 s of the original
    # lives at 1.6..3.2 s of the stretched audio.
    stretched = np.arange(8 * SR, dtype=np.float32)[:, None]
    edits = EditList(segments=[Segment(src_start=2, src_end=4)])
    out = apply_edits(stretched, SR, edits, 1.25)
    assert out.shape[0] == pytest.approx(1.6 * SR, abs=1)
    assert out[100, 0] == 1.6 * SR + 100
    assert edits.output_duration(10, 1.25) == pytest.approx(1.6)
    assert to_output_time(to_source_time(3.3, 1.25), 1.25) == pytest.approx(3.3)


def test_fades_are_equal_power_and_shrink_when_too_long():
    curve_in, curve_out = fade_curve(100, True), fade_curve(100, False)
    np.testing.assert_allclose(curve_in**2 + curve_out**2, 1, atol=1e-6)
    assert curve_in[0] < 0.05 and curve_in[-1] > 0.99
    edits = EditList(segments=[Segment(src_start=0, src_end=1, fade_in_s=2, fade_out_s=2)])
    out = apply_edits(ones(1), SR, edits, 1.0)
    assert out.shape[0] == SR and out[0, 0] < 0.05 and out[-1, 0] < 0.05
    assert out[SR // 2 - 5 : SR // 2 + 5, 0].max() > 0.6  # both fades fit, meeting in the middle


def test_ending_helper_hard_stop_still_avoids_a_click():
    edits = EditList(segments=[Segment(src_start=0, src_end=2)])  # cut before the song's end
    out = apply_edits(ones(5), SR, edits, 1.0)
    assert out.shape[0] == 2 * SR and out[-1, 0] < 0.2


def test_segments_beyond_the_end_are_clipped():
    edits = EditList(segments=[Segment(src_start=1, src_end=99)])
    assert apply_edits(ones(3), SR, edits, 1.0).shape[0] == 2 * SR


@pytest.mark.parametrize(
    "segments",
    [
        [{"src_start": 2, "src_end": 1}],
        [{"src_start": 0, "src_end": 0.01}],
        [{"src_start": 0, "src_end": 2}, {"src_start": 1, "src_end": 3}],
        [{"src_start": 0, "src_end": 1, "fade_in_s": -1}],
    ],
)
def test_invalid_edit_lists_are_rejected(segments):
    with pytest.raises(ValidationError):
        EditList.model_validate({"segments": segments})


def test_canonical_form_is_stable_for_cache_keys():
    a = EditList(segments=[Segment(src_start=1.000001, src_end=2)])
    b = EditList(segments=[Segment(src_start=1.0, src_end=2.0)])
    assert a.canonical() == b.canonical()
    assert a.canonical() != EditList().canonical()
