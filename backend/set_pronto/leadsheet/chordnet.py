"""Large-vocabulary chord recognition (ISMIR 2019, Junyan Jiang et al.), inference only.

Ported from https://github.com/music-x-lab/ISMIR2019-Large-Vocabulary-Chord-Recognition at commit
481f4ce703f8822b99f4037e9104ba1760e21ea3 ("Large-Vocabulary Chord Transcription via Chord Structure
Decomposition"). Original code:

    MIT License
    Copyright (c) 2023 Music X Lab

    Permission is hereby granted, free of charge, to any person obtaining a copy
    of this software and associated documentation files (the "Software"), to deal
    in the Software without restriction, including without limitation the rights
    to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
    copies of the Software, and to permit persons to whom the Software is
    furnished to do so, subject to the following conditions:

    The above copyright notice and this permission notice shall be included in all
    copies or substantial portions of the Software.

    THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
    IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
    FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
    AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
    LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
    OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
    SOFTWARE.

Changes from the original (the maths is unchanged): only the inference path is kept (no training,
datasets or the `mir` framework); the network runs under `torch.inference_mode` on the CPU;
checkpoints load with `weights_only=True`; `np.int` (removed in NumPy 2) became `np.int64`; the
"submission" chord dictionary is inlined; the HMM takes a beat array built from beat times.

torch and librosa are imported lazily: this module is only used inside job subprocesses.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from pathlib import Path

import numpy as np

SAMPLE_RATE = 22050
HOP_LENGTH = 512
FRAME_S = HOP_LENGTH / SAMPLE_RATE

# CQT: 36 bins per octave from F#0, 288 bins; the network sees the 252 bins starting at 18
# (the pitch-shift augmentation margin used in training).
CQT_BINS = 288
CQT_BINS_PER_OCTAVE = 36
SPEC_DIM = 252
SPEC_OFFSET = 6 * 3  # SHIFT_HIGH * SHIFT_STEP

# Chord dictionary used for decoding (the authors' "submission" list, recommended by them).
SUBMISSION_CHORDS = (
    "C:min/b7", "C:min/2", "C:maj/b7", "C:maj/2", "C:sus4(b7)", "C:sus2", "C:sus4", "C:13",
    "C:11", "C:min9", "C:9", "C:maj9", "C:dim7", "C:hdim7", "C:min7", "C:7", "C:maj7",
    "C:min/5", "C:min/b3", "C:maj/5", "C:maj/3", "C:dim", "C:aug", "C:min", "C:maj", "N",
)  # fmt: skip

PITCH_NAMES = ("C", "C#", "D", "Eb", "E", "F", "F#", "G", "Ab", "A", "Bb", "B")

# ---- chord structure -------------------------------------------------------------------------


class _Triad:
    x = -2
    none = 0
    maj = 1
    min = 2
    sus4 = 3
    sus2 = 4
    dim = 5
    aug = 6
    power = 7
    one = 8


class _Limit:
    """Output sizes of the trained network (ChordTypeLimit(6, 3, 3, 2, 2) in the original)."""

    triad = 6
    seventh = 3
    ninth = 3
    eleventh = 2
    thirteenth = 2
    bass_slice_begin = triad * 12 + 1


_BASIC_TYPES = [".", "maj", "min", "sus4", "sus2", "dim", "aug", "5", "1"]
# [triad, seventh, ninth, eleventh, thirteenth]
_EXTENDED_TYPES = {
    "maj6": [_Triad.maj, 0, 0, 0, 1],
    "min6": [_Triad.min, 0, 0, 0, 1],
    "7": [_Triad.maj, 2, 0, 0, 0],
    "maj7": [_Triad.maj, 1, 0, 0, 0],
    "min7": [_Triad.min, 2, 0, 0, 0],
    "minmaj7": [_Triad.min, 1, 0, 0, 0],
    "dim7": [_Triad.dim, 3, 0, 0, 0],
    "hdim7": [_Triad.dim, 2, 0, 0, 0],
    "9": [_Triad.maj, 2, 1, 0, 0],
    "maj9": [_Triad.maj, 1, 1, 0, 0],
    "min9": [_Triad.min, 2, 1, 0, 0],
    "11": [_Triad.maj, 2, 1, 1, 0],
    "min11": [_Triad.min, 2, 1, 1, 0],
    "13": [_Triad.maj, 2, 1, 1, 1],
    "maj13": [_Triad.maj, 1, 1, 1, 1],
    "min13": [_Triad.min, 2, 1, 1, 1],
    "": [_Triad.one, 0, 0, 0, 0],
    "N": [_Triad.none, -2, -2, -2, -2],
    "X": [-2, -2, -2, -2, -2],
}
# added degree -> (degree class, type)
_ADD_NOTES = {
    "7": (7, 1), "b7": (7, 2), "bb7": (7, 3),
    "2": (9, 1), "9": (9, 1), "#9": (9, 2), "b9": (9, 3),
    "4": (11, 1), "11": (11, 1), "#11": (11, 2),
    "13": (13, 1), "b13": (13, 2), "6": (6, 1), "b6": (6, 2), "bb6": (6, 3),
    "#4": (5, _Triad.x), "b5": (5, _Triad.x), "5": (5, _Triad.x), "#5": (5, _Triad.x),
    "b3": (3, _Triad.x), "b2": (3, _Triad.x), "3": (3, _Triad.x),
}  # fmt: skip
_DEGREE_INDEX = [-1, -1, -1, 0, -1, 0, 4, 1, -1, 2, -1, 3, -1, 4]


def _scale_degree_to_semitones(name: str) -> int:
    base = "1*2*34*5*6*78*9".index(name[-1])
    return (base - name.count("b") + name.count("#") + 12) % 12


def _decode_suffix(text: str) -> list[int]:
    add_notes: list[str] = []
    if "(" in text:
        assert text.endswith(")")
        pos = text.index("(")
        add_notes = [n for n in text[pos + 1 : -1].split(",") if not n.startswith("*")]
        text = text[:pos]
    if text in _BASIC_TYPES:
        result = [_BASIC_TYPES.index(text), 0, 0, 0, 0]
    else:
        result = list(_EXTENDED_TYPES[text])
    for note in add_notes:
        if note == "1":
            continue
        if note == "5" and result[0] == _Triad.one:
            result[0] = _Triad.power
            continue
        degree, value = _ADD_NOTES[note]
        result[_DEGREE_INDEX[degree]] = value
    return result


def chord_array(name: str) -> tuple[int, ...]:
    """Network target layout of a chord label: (triad id, bass, 7th, 9th, 11th, 13th)."""
    if name == "N":
        return (0, -1, -2, -2, -2, -2)
    root_name, suffix = name.split(":", 1)
    root = PITCH_NAMES.index(root_name) if root_name in PITCH_NAMES else _parse_root(root_name)
    bass = root
    if "/" in suffix:
        suffix, bass_str = suffix.split("/", 1)
        bass = (_scale_degree_to_semitones(bass_str) + root) % 12
    triad, *ext = _decode_suffix(suffix)
    triad_id = triad if triad <= 0 else (triad - 1) * 12 + 1 + root
    return (triad_id, bass, *ext)


def _parse_root(name: str) -> int:
    value = "C*D*EF*G*A*B".index(name[0])
    for ch in name[1:]:
        value += {"b": -1, "#": 1}[ch]
    return value % 12


def _shift(array: tuple[int, ...], shift: int) -> tuple[int, ...]:
    out = list(array)
    if out[0] > 0:
        base = (out[0] - 1) // 12
        out[0] = base * 12 + (out[0] - 1 + shift) % 12 + 1
    if out[1] >= 0:
        out[1] = (out[1] + shift) % 12
    return tuple(out)


def chord_vocabulary(templates: Sequence[str] = SUBMISSION_CHORDS) -> list[tuple[tuple, str]]:
    """Every template in all 12 keys: [(array, label)], 'N' first (XHMMDecoder's known chords)."""
    pool: dict[tuple, str] = {}
    for name in templates:
        if ":" not in name:
            continue
        array = chord_array(name)
        if -2 in array:
            continue
        suffix = name.split(":", 1)[1]
        for shift in range(12):
            shifted = _shift(array, shift)
            pool.setdefault(shifted, f"{PITCH_NAMES[shift]}:{suffix}")
    return [((0, -1, -1, -1, -1, -1), "N"), *pool.items()]


# ---- HMM decoding ----------------------------------------------------------------------------

DIFF_TRANS_PENALTY = 30.0
BEAT_TRANS_PENALTY = (15.0, 45.0, 100.0)


def beat_array(n_frames: int, beat_times: Sequence[float] | None) -> np.ndarray:
    """1 where a chord may change. Without beats: every frame. With beats: only on beats."""
    arr = np.ones((n_frames,), dtype=np.int8)
    if not beat_times:
        return arr
    frames = sorted({int(round(t / FRAME_S)) for t in beat_times})
    frames = [f for f in frames if 0 <= f < n_frames]
    for a, b in zip(frames, frames[1:], strict=False):
        arr[a + 1 : b] = 0
    return arr


def observation_logprob(
    probs: Sequence[np.ndarray], vocabulary: list[tuple[tuple, str]]
) -> tuple[list[str], np.ndarray]:
    """Log-probability of each known chord per frame (XHMMDecoder.get_chord_tag_obs)."""
    names, rows = [], []
    for array, name in vocabulary:
        if all(array[i] < probs[i].shape[-1] for i in range(6)):
            names.append(name)
            rows.append(list(array))
    arr = np.array(rows, dtype=np.int64)
    arr[:, 1] += 1  # bass: -1 (none) -> column 0
    with np.errstate(divide="ignore"):
        logprob = np.log(probs[0][:, arr[:, 0]])
        has_bass = arr[:, 1] >= 0
        logprob[:, has_bass] += np.log(probs[1][:, arr[has_bass, 1]])
        for i in range(4):
            sel = arr[:, i + 2] >= 0
            logprob[:, sel] += np.log(probs[i + 2][:, arr[sel, i + 2]])
    return names, logprob


def viterbi(logprob: np.ndarray, beats: np.ndarray) -> np.ndarray:
    """Best chord index per frame; changing chord costs a penalty and is only allowed on beats."""
    n_frame, n_chord = logprob.shape
    dp = np.zeros_like(logprob)
    dp[0, 1:] = -np.inf
    dp[0] += logprob[0]
    best_at = np.zeros(n_frame, dtype=np.int64)
    best_at[0] = int(np.argmax(dp[0]))
    pre = np.zeros(logprob.shape, dtype=np.int64)
    pre[0] = -1
    every = np.arange(n_chord)
    for t in range(1, n_frame):
        same = dp[t - 1]
        if beats[t]:
            penalty = DIFF_TRANS_PENALTY if beats[t] == 1 else BEAT_TRANS_PENALTY[beats[t] - 2]
            diff = dp[t - 1, best_at[t - 1]] - penalty
            keep = same > diff
            dp[t] = np.maximum(diff, same) + logprob[t]
            pre[t] = best_at[t - 1]
            pre[t, keep] = every[keep]
        else:
            dp[t] = same + logprob[t]
            pre[t] = every
        best_at[t] = int(np.argmax(dp[t]))
    path = np.zeros(n_frame, dtype=np.int64)
    path[-1] = best_at[-1]
    for t in range(n_frame - 2, -1, -1):
        path[t] = pre[t + 1, path[t + 1]]
    return path


def decode(
    probs: Sequence[np.ndarray], beat_times: Sequence[float] | None = None
) -> list[tuple[float, float, str]]:
    """Averaged network outputs -> chord segments [(start_s, end_s, label)]."""
    names, logprob = observation_logprob(probs, chord_vocabulary())
    path = viterbi(logprob, beat_array(logprob.shape[0], beat_times))
    out: list[tuple[float, float, str]] = []
    start = 0
    for i in range(len(path)):
        if i + 1 == len(path) or path[i + 1] != path[i]:
            out.append((start * FRAME_S, (i + 1) * FRAME_S, names[path[i]]))
            start = i + 1
    return out


# ---- features and network --------------------------------------------------------------------


def cqt(samples: np.ndarray) -> np.ndarray:
    """|hybrid CQT| (frames x 288), mono audio at 22050 Hz."""
    import librosa

    spec = librosa.hybrid_cqt(
        samples,
        sr=SAMPLE_RATE,
        hop_length=HOP_LENGTH,
        fmin=librosa.note_to_hz("F#0"),
        n_bins=CQT_BINS,
        bins_per_octave=CQT_BINS_PER_OCTAVE,
        tuning=None,
    )
    return np.abs(spec).T.astype(np.float32)


def _build_network():
    import torch
    import torch.nn.functional as F
    from torch import nn

    class CNNFeatureExtractor(nn.Module):
        def __init__(self) -> None:
            super().__init__()
            c1, c2, c3, c4 = 16, 32, 64, 80
            self.conv1a = nn.Conv2d(1, c1, (3, 3), padding=(1, 1))
            self.norm1a = nn.InstanceNorm2d(c1)
            self.conv1b = nn.Conv2d(c1, c1, (3, 3), padding=(1, 1))
            self.norm1b = nn.InstanceNorm2d(c1)
            self.conv1c = nn.Conv2d(c1, c1, (3, 3), padding=(1, 1))
            self.norm1c = nn.InstanceNorm2d(c1)
            self.pool1 = nn.MaxPool2d((1, 3))
            self.conv2a = nn.Conv2d(c1, c2, (3, 3), padding=(1, 1))
            self.norm2a = nn.InstanceNorm2d(c2)
            self.conv2b = nn.Conv2d(c2, c2, (3, 3), padding=(1, 1))
            self.norm2b = nn.InstanceNorm2d(c2)
            self.conv2c = nn.Conv2d(c2, c2, (3, 3), padding=(1, 1))
            self.norm2c = nn.InstanceNorm2d(c2)
            self.pool2 = nn.MaxPool2d((1, 3))
            self.conv3a = nn.Conv2d(c2, c3, (3, 3), padding=(1, 1))
            self.norm3a = nn.InstanceNorm2d(c3)
            self.conv3b = nn.Conv2d(c3, c3, (3, 3), padding=(1, 1))
            self.norm3b = nn.InstanceNorm2d(c3)
            self.pool3 = nn.MaxPool2d((1, 4))
            self.conv4a = nn.Conv2d(c3, c4, (3, 3), padding=(1, 0))
            self.norm4a = nn.InstanceNorm2d(c4)
            self.conv4b = nn.Conv2d(c4, c4, (3, 3), padding=(1, 0))
            self.norm4b = nn.InstanceNorm2d(c4)
            self.output_size = 3 * c4

        def forward(self, x):
            batch, seq = x.shape[0], x.shape[1]
            x = x.view((batch, 1, seq, SPEC_DIM))
            for conv, norm in (
                (self.conv1a, self.norm1a),
                (self.conv1b, self.norm1b),
                (self.conv1c, self.norm1c),
            ):
                x = F.selu(norm(conv(x)))
            x = self.pool1(x)
            for conv, norm in (
                (self.conv2a, self.norm2a),
                (self.conv2b, self.norm2b),
                (self.conv2c, self.norm2c),
            ):
                x = F.selu(norm(conv(x)))
            x = self.pool2(x)
            x = F.selu(self.norm3a(self.conv3a(x)))
            x = F.selu(self.norm3b(self.conv3b(x)))
            x = self.pool3(x)
            x = F.selu(self.norm4a(self.conv4a(x)))
            x = F.selu(self.norm4b(self.conv4b(x)))
            return x.transpose(1, 2).contiguous().view((batch, seq, self.output_size))

    class ChordNet(nn.Module):
        def __init__(self) -> None:
            super().__init__()
            self.audio_feature_block = CNNFeatureExtractor()
            # Unused at inference, kept so the checkpoints load strictly.
            self.condition_linear = nn.Linear(
                self.audio_feature_block.output_size + 12 + _Limit.triad + 12, 128
            )
            self.hidden_dim1 = 192
            self.lstm1 = nn.LSTM(
                input_size=self.audio_feature_block.output_size,
                hidden_size=self.hidden_dim1 // 2,
                num_layers=1,
                bidirectional=True,
                batch_first=True,
            )
            self.output_dim1 = _Limit.triad * 12 + 2 + 12
            self.output_dim2 = (
                _Limit.seventh + _Limit.ninth + _Limit.eleventh + _Limit.thirteenth + 4
            )
            self.final_fc1 = nn.Linear(self.hidden_dim1, self.output_dim1 + self.output_dim2)

        def forward(self, x):
            return self.heads(self.audio_feature_block(x))

        def heads(self, x):
            """LSTM and output layer on CNN features (batch x frames x 240)."""
            batch, seq = x.shape[0], x.shape[1]
            x = self.lstm1(x)[0]  # zero initial state, as in the original
            x = self.final_fc1(x).reshape((batch * seq, self.output_dim1 + self.output_dim2))
            b = _Limit.bass_slice_begin
            bass_end = b + 13
            s7 = bass_end + _Limit.seventh + 1
            s9 = s7 + _Limit.ninth + 1
            s11 = s9 + _Limit.eleventh + 1
            s13 = s11 + _Limit.thirteenth + 1
            return (
                x[:, :b],
                x[:, b:bass_end],
                x[:, bass_end:s7],
                x[:, s7:s9],
                x[:, s9:s11],
                x[:, s11:s13],
            )

    torch.set_grad_enabled(False)
    return ChordNet


# Frames per convolution chunk. A CPU 3x3 convolution over a whole song allocates a buffer of
# 9 x channels x frames x bins (gigabytes for a 5-minute song); convolutions only look one frame
# back and ahead, so running them per chunk (with one frame of overlap) gives identical output.
CONV_CHUNK_FRAMES = 1024


def _conv_chunked(x, conv):
    """`conv(x)` computed in time chunks (x: batch x channels x frames x bins)."""
    import torch
    import torch.nn.functional as F

    pad_t, pad_f = conv.padding
    xp = F.pad(x, (0, 0, pad_t, pad_t))  # zero frames at both ends, like the layer's own padding
    frames, bins = x.shape[2], x.shape[3]
    out_bins = bins + 2 * pad_f - (conv.kernel_size[1] - 1)
    out = torch.empty((x.shape[0], conv.out_channels, frames, out_bins), dtype=x.dtype)
    for a in range(0, frames, CONV_CHUNK_FRAMES):
        b = min(a + CONV_CHUNK_FRAMES, frames)
        chunk = xp[:, :, a : b + 2 * pad_t]
        out[:, :, a:b] = F.conv2d(chunk, conv.weight, conv.bias, padding=(0, pad_f))
    del xp
    return out


def _features(block, x):
    """CNNFeatureExtractor.forward with chunked convolutions (instance norm on the whole song)."""
    import torch
    import torch.nn.functional as F

    batch, seq = x.shape[0], x.shape[1]
    x = x.view((batch, 1, seq, SPEC_DIM))
    stages = [
        ["1a", "1b", "1c", block.pool1],
        ["2a", "2b", "2c", block.pool2],
        ["3a", "3b", block.pool3],
        ["4a", "4b"],
    ]
    for stage in stages:
        for step in stage:
            if isinstance(step, str):
                y = _conv_chunked(x, getattr(block, f"conv{step}"))
                del x
                # InstanceNorm2d (no affine), in place to keep one full-size tensor alive.
                var, mean = torch.var_mean(y, dim=(2, 3), keepdim=True, correction=0)
                eps = getattr(block, f"norm{step}").eps
                x = F.selu(y.sub_(mean).div_(torch.sqrt(var + eps)), inplace=True)
                del y
            else:
                x = step(x)
    return x.transpose(1, 2).contiguous().view((batch, seq, block.output_size))


def network_outputs(spec: np.ndarray, net) -> list[np.ndarray]:
    """Per-frame softmax outputs (triad, bass, 7th, 9th, 11th, 13th) of one ensemble member."""
    import torch
    import torch.nn.functional as F

    seq = spec.shape[0]
    x = torch.from_numpy(np.ascontiguousarray(spec[:, SPEC_OFFSET : SPEC_OFFSET + SPEC_DIM]))
    with torch.inference_mode():
        outputs = net.heads(_features(net.audio_feature_block, x.view((1, seq, SPEC_DIM))))
        return [F.softmax(o, dim=1).numpy() for o in outputs]


def load_network(path: Path):
    import torch

    net = _build_network()()
    state = torch.load(str(path), map_location="cpu", weights_only=True)
    net.load_state_dict(state["net"])
    net.eval()
    return net


def recognize(
    samples: np.ndarray,
    checkpoints: Sequence[Path],
    beat_times: Sequence[float] | None = None,
    progress: Callable[[float], None] | None = None,
) -> list[tuple[float, float, str]]:
    """Chord segments of a mono 22050 Hz signal using the ensemble of checkpoints."""
    report = progress or (lambda _f: None)
    spec = cqt(samples)
    report(0.3)
    summed: list[np.ndarray] | None = None
    for i, path in enumerate(checkpoints):
        out = network_outputs(spec, load_network(path))
        summed = out if summed is None else [a + b for a, b in zip(summed, out, strict=True)]
        report(0.3 + 0.6 * (i + 1) / len(checkpoints))
    assert summed is not None
    probs = [s / len(checkpoints) for s in summed]
    segments = decode(probs, beat_times)
    report(1.0)
    return segments
