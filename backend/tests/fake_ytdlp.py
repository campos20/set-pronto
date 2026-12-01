#!/usr/bin/env python3
"""Stand-in for yt-dlp in tests: honours -o, prints the --print/--progress lines the app parses."""

import json
import math
import struct
import sys
import wave

args = sys.argv[1:]
if "--version" in args:
    print("2099.01.01")
    sys.exit(0)
url = args[-1]
if "unavailable" in url or url.endswith("AAAAAAAAAAA"):
    print("ERROR: [youtube] AAAAAAAAAAA: Video unavailable", file=sys.stderr)
    sys.exit(1)
template = args[args.index("-o") + 1]
video_id = url.split("v=")[-1]
path = template.replace("%(id)s", video_id).replace("%(ext)s", "wav")
meta = {
    "title": "Minha Canção (Official Music Video)",
    "uploader": "Banda Exemplo - Topic",
    "channel": "Banda Exemplo - Topic",
    "artist": None,
    "track": None,
    "id": video_id,
}
print("@@meta " + json.dumps(meta), flush=True)
for pct in (0.0, 50.0, 100.0):
    print(f"@@progress {pct:5.1f}%", flush=True)
with wave.open(path, "wb") as w:
    w.setnchannels(2)
    w.setsampwidth(2)
    w.setframerate(22050)
    frames = b"".join(
        struct.pack("<hh", int(8000 * math.sin(i / 10)), int(8000 * math.sin(i / 10)))
        for i in range(22050 * 2)
    )
    w.writeframes(frames)
print("@@file " + json.dumps(path), flush=True)
