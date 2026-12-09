"""Note transcription with Spotify's Basic Pitch (ICASSP 2022), inference only, on ONNX Runtime.

Ported from https://github.com/spotify/basic-pitch at v0.4.0 (commit
9991303bba609a3b93089d13ec80d1d495083596): `inference.py` (windowing, unwrapping) and
`note_creation.py` (onset peak picking, the "melodia trick", frame-to-time correction).

    Copyright 2022 Spotify AB

    Licensed under the Apache License, Version 2.0 (the "License");
    you may not use this file except in compliance with the License.
    You may obtain a copy of the License at

        http://www.apache.org/licenses/LICENSE-2.0

    Unless required by applicable law or agreed to in writing, software
    distributed under the License is distributed on an "AS IS" BASIS,
    WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
    See the License for the specific language governing permissions and
    limitations under the License.

Changes from the original: only the ONNX model path is kept (no TensorFlow/CoreML/TFLite); no
pitch bends or MIDI writing; audio is passed in as samples instead of read from a file; librosa's
frames_to_time and hz_to_midi are replaced by their one-line formulas. Defaults are the
library's (onset 0.5, frame 0.3, minimum note 127.7 ms, melodia trick on).

onnxruntime and scipy are imported lazily: this module only runs inside job subprocesses.
"""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

import numpy as np

SAMPLE_RATE = 22050
FFT_HOP = 256
ANNOTATIONS_FPS = SAMPLE_RATE // FFT_HOP  # 86
AUDIO_WINDOW_LENGTH = 2
ANNOT_N_FRAMES = ANNOTATIONS_FPS * AUDIO_WINDOW_LENGTH  # 172
AUDIO_N_SAMPLES = SAMPLE_RATE * AUDIO_WINDOW_LENGTH - FFT_HOP  # 43844
N_OVERLAPPING_FRAMES = 30
OVERLAP_LEN = N_OVERLAPPING_FRAMES * FFT_HOP
HOP_SIZE = AUDIO_N_SAMPLES - OVERLAP_LEN
MIDI_OFFSET = 21
MAX_FREQ_IDX = 87

ONSET_THRESHOLD = 0.5
FRAME_THRESHOLD = 0.3
MINIMUM_NOTE_LENGTH_MS = 127.70
ENERGY_TOL = 11

ONNX_INPUT = "serving_default_input_2:0"
ONNX_OUTPUTS = ("StatefulPartitionedCall:1", "StatefulPartitionedCall:2")  # note, onset

Note = tuple[float, float, int, float]  # (start_s, end_s, midi pitch, amplitude 0-1)


def _windows(samples: np.ndarray):
    padded = np.concatenate([np.zeros(OVERLAP_LEN // 2, dtype=np.float32), samples])
    for i in range(0, padded.shape[0], HOP_SIZE):
        window = padded[i : i + AUDIO_N_SAMPLES]
        if len(window) < AUDIO_N_SAMPLES:
            window = np.pad(window, (0, AUDIO_N_SAMPLES - len(window)))
        yield window.reshape(1, AUDIO_N_SAMPLES, 1).astype(np.float32)


def _unwrap(output: np.ndarray, original_length: int) -> np.ndarray:
    n_olap = N_OVERLAPPING_FRAMES // 2
    output = output[:, n_olap:-n_olap, :]
    n_frames = int(np.floor(original_length * (ANNOTATIONS_FPS / SAMPLE_RATE)))
    return output.reshape(output.shape[0] * output.shape[1], output.shape[2])[:n_frames]


def run_model(
    samples: np.ndarray, model_path: Path, progress: Callable[[float], None] | None = None
) -> tuple[np.ndarray, np.ndarray]:
    """Frame and onset activations (frames x 88) for mono audio at 22050 Hz."""
    import onnxruntime as ort

    options = ort.SessionOptions()
    options.intra_op_num_threads = 2
    session = ort.InferenceSession(str(model_path), options, providers=["CPUExecutionProvider"])
    notes, onsets = [], []
    windows = list(_windows(samples))
    for i, window in enumerate(windows):
        note, onset = session.run(list(ONNX_OUTPUTS), {ONNX_INPUT: window})
        notes.append(note)
        onsets.append(onset)
        if progress:
            progress((i + 1) / len(windows))
    n = len(samples)
    return _unwrap(np.concatenate(notes), n), _unwrap(np.concatenate(onsets), n)


def model_frames_to_time(n_frames: int) -> np.ndarray:
    original = np.arange(n_frames) * FFT_HOP / SAMPLE_RATE
    window_numbers = np.floor(np.arange(n_frames) / ANNOT_N_FRAMES)
    # The original's "magic number" (0.0018) aligns the windows' frames with the audio.
    window_offset = (FFT_HOP / SAMPLE_RATE) * (ANNOT_N_FRAMES - AUDIO_N_SAMPLES / FFT_HOP) + 0.0018
    return original - window_offset * window_numbers


def _inferred_onsets(onsets: np.ndarray, frames: np.ndarray, n_diff: int = 2) -> np.ndarray:
    diffs = []
    for n in range(1, n_diff + 1):
        appended = np.concatenate([np.zeros((n, frames.shape[1])), frames])
        diffs.append(appended[n:, :] - appended[:-n, :])
    frame_diff = np.min(diffs, axis=0)
    frame_diff[frame_diff < 0] = 0
    frame_diff[:n_diff, :] = 0
    peak = np.max(frame_diff)
    if peak > 0:
        frame_diff = np.max(onsets) * frame_diff / peak
    return np.max([onsets, frame_diff], axis=0)


def notes_from_activations(
    frames: np.ndarray,
    onsets: np.ndarray,
    onset_thresh: float = ONSET_THRESHOLD,
    frame_thresh: float = FRAME_THRESHOLD,
    min_note_len: int | None = None,
    melodia_trick: bool = True,
    energy_tol: int = ENERGY_TOL,
) -> list[tuple[int, int, int, float]]:
    """output_to_notes_polyphonic: [(start_frame, end_frame, midi pitch, amplitude)]."""
    import scipy.signal

    if min_note_len is None:
        min_note_len = int(np.round(MINIMUM_NOTE_LENGTH_MS / 1000 * (SAMPLE_RATE / FFT_HOP)))
    n_frames = frames.shape[0]
    if n_frames == 0:
        return []
    onsets = _inferred_onsets(onsets, frames)
    peak_thresh = np.zeros(onsets.shape)
    peaks = scipy.signal.argrelmax(onsets, axis=0)
    peak_thresh[peaks] = onsets[peaks]
    onset_idx = np.where(peak_thresh >= onset_thresh)
    onset_times = onset_idx[0][::-1]  # backwards in time
    onset_freqs = onset_idx[1][::-1]
    remaining = frames.astype(np.float64).copy()

    events = []
    for start, freq in zip(onset_times, onset_freqs, strict=True):
        if start >= n_frames - 1:
            continue
        i, k = start + 1, 0
        while i < n_frames - 1 and k < energy_tol:
            k = k + 1 if remaining[i, freq] < frame_thresh else 0
            i += 1
        i -= k
        if i - start <= min_note_len:
            continue
        remaining[start:i, freq] = 0
        if freq < MAX_FREQ_IDX:
            remaining[start:i, freq + 1] = 0
        if freq > 0:
            remaining[start:i, freq - 1] = 0
        amplitude = float(np.mean(frames[start:i, freq]))
        events.append((int(start), int(i), int(freq) + MIDI_OFFSET, amplitude))

    if melodia_trick:
        while np.max(remaining) > frame_thresh:
            i_mid, freq = np.unravel_index(np.argmax(remaining), remaining.shape)
            remaining[i_mid, freq] = 0
            i, k = i_mid + 1, 0
            while i < n_frames - 1 and k < energy_tol:
                k = k + 1 if remaining[i, freq] < frame_thresh else 0
                remaining[i, freq] = 0
                if freq < MAX_FREQ_IDX:
                    remaining[i, freq + 1] = 0
                if freq > 0:
                    remaining[i, freq - 1] = 0
                i += 1
            i_end = i - 1 - k
            i, k = i_mid - 1, 0
            while i > 0 and k < energy_tol:
                k = k + 1 if remaining[i, freq] < frame_thresh else 0
                remaining[i, freq] = 0
                if freq < MAX_FREQ_IDX:
                    remaining[i, freq + 1] = 0
                if freq > 0:
                    remaining[i, freq - 1] = 0
                i -= 1
            i_start = i + 1 + k
            if i_end - i_start <= min_note_len:
                continue
            amplitude = float(np.mean(frames[i_start:i_end, freq]))
            events.append((int(i_start), int(i_end), int(freq) + MIDI_OFFSET, amplitude))
    return events


def transcribe(
    samples: np.ndarray, model_path: Path, progress: Callable[[float], None] | None = None
) -> list[Note]:
    """Notes of mono 22050 Hz audio, sorted by start: [(start_s, end_s, pitch, amplitude)]."""
    frames, onsets = run_model(samples, model_path, progress)
    times = model_frames_to_time(frames.shape[0])
    events = notes_from_activations(frames, onsets)
    out = [(float(times[s]), float(times[min(e, len(times) - 1)]), p, a) for s, e, p, a in events]
    return sorted(out)
