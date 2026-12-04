"""Adapter for the `audio-separator` package (UVR MDX-Net and Roformer models).

Heavy imports (torch, onnxruntime, audio_separator) happen inside methods: this module is only used
from the job subprocess.
"""

from __future__ import annotations

import contextlib
import logging
import shutil
from collections.abc import Iterator
from pathlib import Path

from ...core.errors import AppError
from ...core.system import total_ram_gb
from ..registry import ModelSpec
from .base import ProgressFn

log = logging.getLogger(__name__)

# CoreML (Apple GPU/Neural Engine) runs ONNX models ~1.8x faster than CPU but peaks at ~4 GB RSS
# versus ~2.6 GB (measured with UVR-MDX-NET-Inst_HQ_4, independent of song length). On 8 GB machines
# that risks heavy swapping, so it is only used with enough RAM.
COREML_MIN_RAM_GB = 12

# Progress split: model loading, then inference (reported by the engine), then writing files.
LOAD_SHARE, INFER_SHARE = 0.10, 0.85


def _is_gpu_oom(exc: BaseException) -> bool:
    text = str(exc).lower()
    return any(s in text for s in ("out of memory", "mps backend", "mps", "coreml"))


class PassProgress:
    """Maps the engine's successive inference loops onto one monotonic 0..1 progress value."""

    def __init__(self, passes: int, report: ProgressFn) -> None:
        self.passes = passes
        self.report = report
        self.done_passes = 0
        self.best = 0.0

    def update(self, fraction_of_pass: float) -> None:
        value = min((self.done_passes + fraction_of_pass) / self.passes, 1.0)
        if value > self.best:
            self.best = value
            self.report(value)

    def pass_finished(self) -> None:
        self.done_passes += 1


@contextlib.contextmanager
def _engine_progress(passes: int, report: ProgressFn) -> Iterator[None]:
    """Route audio-separator's tqdm loops to our progress callback."""
    from types import SimpleNamespace

    from audio_separator.separator.architectures import mdx_separator, mdxc_separator
    from audio_separator.separator.uvr_lib_v5.demucs import apply as demucs_apply

    modules = [mdx_separator, mdxc_separator, demucs_apply]
    originals = [m.tqdm for m in modules]
    tracker = PassProgress(passes, report)

    def tracking_tqdm(iterable=None, *args, **kwargs):
        items = list(iterable) if iterable is not None else []
        total = len(items) or 1
        for i, item in enumerate(items):
            yield item
            tracker.update((i + 1) / total)
        tracker.pass_finished()

    mdx_separator.tqdm = tracking_tqdm
    mdxc_separator.tqdm = tracking_tqdm
    # Demucs calls `tqdm.tqdm(...)` on the module once per shift and per model of the bag.
    demucs_apply.tqdm = SimpleNamespace(tqdm=tracking_tqdm)
    try:
        yield
    finally:
        for m, original in zip(modules, originals, strict=True):
            m.tqdm = original


class AudioSeparatorAdapter:
    def __init__(self, model: ModelSpec, models_dir: Path, force_cpu: bool = False) -> None:
        self.model = model
        self.models_dir = models_dir
        self.force_cpu = force_cpu

    def separate(self, audio_path: Path, out_dir: Path, progress: ProgressFn) -> dict[str, Path]:
        try:
            return self._separate(audio_path, out_dir, progress, cpu=self.force_cpu)
        except AppError:
            raise
        except Exception as exc:
            if self.force_cpu or not _is_gpu_oom(exc):
                raise
            log.warning("GPU separation failed (%s); retrying on CPU", exc)
            shutil.rmtree(out_dir, ignore_errors=True)
            return self._separate(audio_path, out_dir, progress, cpu=True)

    def _separate(
        self, audio_path: Path, out_dir: Path, progress: ProgressFn, cpu: bool
    ) -> dict[str, Path]:
        import torch
        from audio_separator.separator import Separator

        out_dir.mkdir(parents=True, exist_ok=True)
        sep = Separator(
            model_file_dir=str(self.models_dir),
            output_dir=str(out_dir),
            output_format="WAV",
            log_level=logging.WARNING,
        )
        if cpu:
            sep.torch_device = torch.device("cpu")
            sep.onnx_execution_provider = ["CPUExecutionProvider"]
        elif sep.onnx_execution_provider == ["CoreMLExecutionProvider"] and (
            total_ram_gb() < COREML_MIN_RAM_GB
        ):
            sep.onnx_execution_provider = ["CPUExecutionProvider"]
        log.info(
            "Separating with %s (torch=%s, onnx=%s)",
            self.model.id,
            sep.torch_device,
            sep.onnx_execution_provider,
        )

        sep.load_model(self.model.entry_file)
        progress(LOAD_SHARE)

        # Our stem names become the file names: {"Instrumental": "instrumental", ...}
        names = {engine: ours for ours, engine in self.model.outputs.items()}
        with _engine_progress(
            self.model.engine_passes, lambda f: progress(LOAD_SHARE + INFER_SHARE * f)
        ):
            written = sep.separate(str(audio_path), custom_output_names=names)

        stems: dict[str, Path] = {}
        for ours in self.model.outputs:
            matches = [Path(w) for w in written if Path(w).stem == ours]
            path = matches[0] if matches else out_dir / f"{ours}.wav"
            if not path.is_absolute():
                path = out_dir / path
            if not path.is_file():
                raise AppError("separation_output_missing", f"{ours} not found in {written}")
            stems[ours] = path
        progress(1.0)
        return stems
