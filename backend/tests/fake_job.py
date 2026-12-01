"""Stand-in for `run-job` in scheduler tests. Usage: fake_job.py <behavior>"""

import sys
import time

sys.path.insert(0, sys.argv[2])
from set_pronto.jobs.protocol import encode  # noqa: E402

behavior = sys.argv[1]
out = sys.stdout
print("library noise that must be ignored")
out.write(encode({"event": "progress", "progress": 0.5, "eta_s": 1.0}))
out.flush()
if behavior == "ok":
    out.write(encode({"event": "result", "result": {"ok": True}}))
elif behavior == "fail":
    out.write(encode({"event": "error", "error_code": "audio_unreadable", "message": "x"}))
    sys.exit(1)
elif behavior == "crash":
    sys.exit(3)
elif behavior == "sleep":
    time.sleep(30)
