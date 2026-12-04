# Third-party software bundled with Set Pronto

Set Pronto is licensed under the GNU General Public License v3.0 (see LICENSE).

| Component | License | Source |
|---|---|---|
| FFmpeg / FFprobe 6.x (static builds from ffmpeg-static b6.1.1) | GPL-3.0 (this build enables GPL components) | https://ffmpeg.org/download.html · https://github.com/eugeneware/ffmpeg-static |
| Rubber Band Library 4.0.0 (command-line tool, run as a separate process) | GPL-2.0-or-later | https://breakfastquay.com/rubberband/ · source: https://breakfastquay.com/files/releases/rubberband-4.0.0.tar.bz2 |
| libsndfile 1.2.2 (inside Rubber Band on Windows and Linux) | LGPL-2.1-or-later | https://github.com/libsndfile/libsndfile |
| yt-dlp | Unlicense | https://github.com/yt-dlp/yt-dlp |
| Python (CPython) | PSF License | https://www.python.org/ |
| PyTorch | BSD-3-Clause | https://github.com/pytorch/pytorch |
| FastAPI, Starlette, Uvicorn, Pydantic | MIT / BSD-3-Clause | https://github.com/fastapi/fastapi |
| audio-separator, onnx2torch | MIT | https://github.com/nomadkaraoke/python-audio-separator |
| ONNX Runtime, librosa, torchvision, mutagen | MIT / ISC / BSD-3-Clause / GPL-2.0-or-later | https://onnxruntime.ai · https://librosa.org · https://github.com/pytorch/vision · https://github.com/quodlibet/mutagen |
| NumPy | BSD-3-Clause | https://github.com/numpy/numpy |
| python-soundfile / libsndfile | BSD-3-Clause / LGPL-2.1 | https://github.com/bastibe/python-soundfile |
| Electron / Chromium | MIT / BSD-style | https://github.com/electron/electron |
| React, i18next, TanStack Query | MIT | https://react.dev · https://www.i18next.com · https://tanstack.com/query |

AI separation models are not bundled. They are downloaded on demand (vocal-removal models from the Hugging Face
Hub, the Demucs instrument-separation models from Meta's public download server), and each model's license is
shown in the Model Manager.
