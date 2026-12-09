import pytest
import yaml
from pydantic import ValidationError

from set_pronto.core.errors import NotFound
from set_pronto.jobs.stems import stems_key
from set_pronto.separation.registry import load_registry, parse_registry

SHA = "a" * 64


def model(**over):
    m = {
        "id": "m1",
        "version": 1,
        "label_key": "models.m1",
        "mode": "instrumental",
        "tier": "fast",
        "engine": "audio_separator",
        "arch": "x",
        "entry_file": "m1.onnx",
        "outputs": {"instrumental": "Instrumental", "vocals": "Vocals"},
        "min_ram_gb": 4,
        "license": "x",
        "source_url": "https://example.com",
        "files": [
            {
                "name": "m1.onnx",
                "sha256": SHA,
                "size": 10,
                "hf": {"repo": "o/r", "revision": "b" * 40},
            }
        ],
    }
    m.update(over)
    return m


def reg(*models):
    return parse_registry(yaml.safe_dump({"schema": 1, "models": list(models)}))


def test_bundled_registry_is_valid_and_complete():
    r = load_registry()
    for mode in ("instrumental", "keep_backing_vocals", "stems"):
        for tier in ("fast", "best"):
            m = r.model_for(mode, tier)
            assert m is not None and m.size > 0
            assert all(f.download_url.startswith("https://") for f in r.shared_for(m) + m.files)
    assert r.model_for("original", "fast") is None


def test_hf_url_uses_pinned_revision():
    f = reg(model()).models[0].files[0]
    assert f.download_url == f"https://huggingface.co/o/r/resolve/{'b' * 40}/m1.onnx"


@pytest.mark.parametrize(
    "bad",
    [
        {"entry_file": "other.onnx"},
        {"outputs": {"instrumental": "I"}},
        {"outputs": {"instrumental": "I", "vocals": "V", "drums": "D"}},  # 2-stem modes: exactly 2
        {"mode": "stems", "outputs": {"vocals": "V"}},  # stems: two or more
        {"mode": "stems", "outputs": {"instrumental": "I", "vocals": "V"}},
        {"mode": "stems", "outputs": {"vocals": "V", "kazoo": "K"}},  # unknown stem name
        {"files": [{"name": "m1.onnx", "sha256": SHA, "size": 10}]},  # no source
        {
            "files": [
                {
                    "name": "m1.onnx",
                    "sha256": SHA,
                    "size": 10,
                    "hf": {"repo": "o/r", "revision": "main"},
                }
            ]
        },  # branch, not commit
        {"files": [{"name": "m1.onnx", "sha256": SHA, "size": 10, "url": "http://x"}]},
        {"mode": "chords", "engine": "chordnet"},  # a chords model has no outputs
        {"mode": "chords", "outputs": {}},  # ... and runs on the chordnet engine
        {"engine": "chordnet"},  # chordnet does not separate
        {"mode": "notes", "engine": "chordnet", "outputs": {}},  # notes run on basicpitch
        {"mode": "chords", "engine": "basicpitch", "outputs": {}},
    ],
)
def test_invalid_models_are_rejected(bad):
    with pytest.raises(ValidationError):
        reg(model(**bad))


def test_one_model_per_mode_and_tier():
    with pytest.raises(ValidationError):
        reg(model(), model(id="m2"))


def test_stems_models_map_to_the_stems_mode():
    stems = model(id="s1", mode="stems", outputs={"vocals": "Vocals", "drums": "Drums"})
    r = reg(model(), stems)
    assert r.model_for("stems", "fast").id == "s1"
    assert set(r.model_for("stems", "fast").stems) == {"vocals", "drums"}
    assert r.model_for("instrumental", "fast").id == "m1"
    with pytest.raises(NotFound):
        r.model_for("stems", "best")


def test_chord_model():
    r = load_registry()
    m = r.chord_model()
    assert (m.mode, m.engine, m.outputs) == ("chords", "chordnet", {})
    assert len(m.files) == 5 and all(f.url and "481f4ce7" in f.url for f in m.files)
    assert r.shared_for(m) == []
    chords = model(id="c1", mode="chords", engine="chordnet", outputs={})
    assert reg(model(), chords).chord_model().id == "c1"
    with pytest.raises(NotFound):
        reg(model()).chord_model()


def test_notes_model():
    m = load_registry().notes_model()
    assert (m.mode, m.engine, m.outputs) == ("notes", "basicpitch", {})
    assert len(m.files) == 1 and "9991303b" in m.files[0].url
    with pytest.raises(NotFound):
        reg(model()).notes_model()


def test_unknown_model():
    with pytest.raises(NotFound):
        reg(model()).get("nope")


def test_revision_and_stems_key_change_with_model_identity():
    base = reg(model()).models[0]
    bumped = reg(model(version=2)).models[0]
    new_file = reg(
        model(
            files=[
                {
                    "name": "m1.onnx",
                    "sha256": "c" * 64,
                    "size": 10,
                    "hf": {"repo": "o/r", "revision": "b" * 40},
                }
            ]
        )
    ).models[0]
    assert len({base.revision, bumped.revision, new_file.revision}) == 3
    assert stems_key("s1", base) == stems_key("s1", base)
    assert stems_key("s1", base) != stems_key("s2", base)
    assert stems_key("s1", base) != stems_key("s1", bumped)


def test_pass_progress_is_monotonic_across_engine_loops():
    from set_pronto.separation.adapters.audio_separator import PassProgress

    seen = []
    p = PassProgress(2, seen.append)
    for f in (0.5, 1.0):
        p.update(f)
    p.pass_finished()
    for f in (0.2, 1.0):
        p.update(f)
    p.pass_finished()
    p.update(0.5)  # an unexpected extra loop never moves progress backwards
    assert seen == [0.25, 0.5, 0.6, 1.0]
