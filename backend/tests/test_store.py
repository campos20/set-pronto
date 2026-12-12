import hashlib
import threading

import pytest
import yaml

from set_pronto.core.errors import AppError
from set_pronto.separation import store as store_mod
from set_pronto.separation.registry import parse_registry
from set_pronto.separation.store import ModelStore

WEIGHTS = b"w" * 5000
SHARED = b'{"k": 1}'


def sha(b):
    return hashlib.sha256(b).hexdigest()


def registry(weights=WEIGHTS):
    def files(name):
        return [
            {
                "name": name,
                "sha256": sha(weights),
                "size": len(weights),
                "url": f"https://x/{name}",
            }
        ]

    base = {
        "version": 1,
        "label_key": "k",
        "engine": "audio_separator",
        "arch": "a",
        "outputs": {"instrumental": "I", "vocals": "V"},
        "min_ram_gb": 1,
        "license": "l",
        "source_url": "https://x",
    }
    return parse_registry(
        yaml.safe_dump(
            {
                "schema": 1,
                "shared_files": {
                    "audio_separator": [
                        {
                            "name": "shared.json",
                            "sha256": sha(SHARED),
                            "size": len(SHARED),
                            "url": "https://x/shared.json",
                        }
                    ]
                },
                "models": [
                    {
                        **base,
                        "id": "a",
                        "mode": "instrumental",
                        "tier": "fast",
                        "entry_file": "a.onnx",
                        "files": files("a.onnx"),
                    },
                    {
                        **base,
                        "id": "b",
                        "mode": "karaoke",
                        "tier": "fast",
                        "entry_file": "b.onnx",
                        "files": files("b.onnx"),
                    },
                ],
            }
        )
    )


class FakeResponse:
    def __init__(self, body, status=200):
        self.body, self.status_code = body, status

    def iter_content(self, n):
        for i in range(0, len(self.body), n):
            yield self.body[i : i + n]

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


@pytest.fixture
def served(monkeypatch):
    calls = []
    content = {
        "https://x/a.onnx": WEIGHTS,
        "https://x/b.onnx": WEIGHTS,
        "https://x/shared.json": SHARED,
    }

    def fake_get(url, headers=None, stream=True, timeout=None):
        calls.append((url, headers or {}))
        body = content[url]
        rng = (headers or {}).get("Range")
        if rng:
            start = int(rng.split("=")[1].rstrip("-"))
            return FakeResponse(body[start:], 206)
        return FakeResponse(body)

    monkeypatch.setattr(store_mod.requests, "get", fake_get)
    monkeypatch.setattr(store_mod, "CHUNK", 1024)
    return calls


def test_install_verifies_and_reports_progress(tmp_path, served):
    reg = registry()
    s = ModelStore(tmp_path, reg)
    m = reg.get("a")
    assert not s.status(m).installed
    assert s.missing_bytes(m) == len(WEIGHTS) + len(SHARED)
    seen = []
    s.install(m, seen.append)
    assert s.status(m).installed
    assert s.status(m).size_on_disk == len(WEIGHTS)
    assert seen[-1] == 1.0 and seen == sorted(seen)
    assert not list(tmp_path.glob("*.part"))


def test_resumes_partial_download(tmp_path, served):
    reg = registry()
    (tmp_path / "a.onnx.part").write_bytes(WEIGHTS[:3000])
    (tmp_path / "shared.json").write_bytes(SHARED)
    ModelStore(tmp_path, reg).install(reg.get("a"))
    assert served == [("https://x/a.onnx", {"Range": "bytes=3000-"})]
    assert (tmp_path / "a.onnx").read_bytes() == WEIGHTS


def test_checksum_mismatch_discards_file(tmp_path, served):
    reg = registry(weights=b"something else entirely")
    with pytest.raises(AppError) as err:
        ModelStore(tmp_path, reg).install(reg.get("a"))
    assert err.value.error_code == "model_checksum_mismatch"
    assert not (tmp_path / "a.onnx").exists() and not (tmp_path / "a.onnx.part").exists()


def test_delete_keeps_shared_files_while_another_model_uses_them(tmp_path, served):
    reg = registry()
    s = ModelStore(tmp_path, reg)
    s.install(reg.get("a"))
    s.install(reg.get("b"))
    s.delete(reg.get("a"))
    assert not (tmp_path / "a.onnx").exists()
    assert (tmp_path / "shared.json").exists() and s.status(reg.get("b")).installed
    s.delete(reg.get("b"))
    assert not (tmp_path / "shared.json").exists()


def test_two_models_can_download_the_shared_files_at_the_same_time(tmp_path, served, monkeypatch):
    """Both have written the shared file before either moves it into place."""
    reg = registry()
    barrier = threading.Barrier(2, timeout=5)
    fake_get = store_mod.requests.get

    class Simultaneous(FakeResponse):
        def iter_content(self, n):
            yield from super().iter_content(n)
            barrier.wait()

    def get(url, **kwargs):
        resp = fake_get(url, **kwargs)
        return Simultaneous(resp.body) if url.endswith("shared.json") else resp

    monkeypatch.setattr(store_mod.requests, "get", get)
    errors = []

    def install(model_id):
        try:
            ModelStore(tmp_path, reg).install(reg.get(model_id))
        except Exception as exc:
            errors.append(exc)

    threads = [threading.Thread(target=install, args=(i,)) for i in ("a", "b")]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert errors == []
    assert all(ModelStore(tmp_path, reg).status(reg.get(i)).installed for i in ("a", "b"))
    assert (tmp_path / "shared.json").read_bytes() == SHARED
    assert not list(tmp_path.glob("*.part"))
