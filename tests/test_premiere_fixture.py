"""The standing Premiere verify fixture (tools/premiere/fixture.py), offline."""
import importlib.util
import json
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("fixture", REPO / "tools" / "premiere" / "fixture.py")
fixture = importlib.util.module_from_spec(spec)
sys.modules["fixture"] = fixture
spec.loader.exec_module(fixture)

MANIFEST = json.loads(fixture.MANIFEST.read_text(encoding="utf-8"))


def _saved(sequences: dict) -> dict:
    """read_project output for the manifest's `sequences` shape, as Premiere would save it."""
    out = []
    for name, tracks in sequences.items():
        seq = {"name": name, "video_tracks": [], "audio_tracks": []}
        for key, clips in tracks.items():
            kind = "video_tracks" if key[0] == "V" else "audio_tracks"
            saved = []
            for c in clips:
                source = c.get("source")
                clip = {"start": 0.0, "end": c["duration"] + 0.001,
                        "effects": [{"match_name": "AE.ADBE Motion"}]
                        + [{"match_name": e, **({"text": {"text": c["text"]}} if "text" in c else {})}
                           for e in c.get("effects", [])]}
                if source and source.endswith(".mp4"):
                    clip["media_path"] = "E:\\some\\checkout\\output\\verify-cutdeck\\media\\" + source
                elif source:
                    clip["nested_sequence"] = source
                saved.append(clip)
            seq[kind].append({"index": int(key[1:]) - 1, "clips": saved})
        seq["video_tracks"].append({"index": 9, "clips": []})  # an empty preset track is ignored
        out.append(seq)
    return {"path": "x.prproj", "sequences": out}


def _check(monkeypatch, project: dict) -> int:
    monkeypatch.setattr(fixture, "read_project", lambda path: project)
    with pytest.raises(SystemExit) as exit_:
        fixture.check(Path("x.prproj"))
    return exit_.value.code


def test_check_passes_on_the_manifest(monkeypatch, capsys):
    assert _check(monkeypatch, _saved(MANIFEST["sequences"])) == 0
    assert "0 difference(s)" in capsys.readouterr().out


def test_check_fails_on_a_missing_clip(monkeypatch, capsys):
    project = _saved(MANIFEST["sequences"])
    layered = next(s for s in project["sequences"] if s["name"] == "fixture layered")
    layered["video_tracks"] = [t for t in layered["video_tracks"] if t["index"] != 1]
    assert _check(monkeypatch, project) == 1
    assert "fixture layered V2: 0 clip(s), want 1" in capsys.readouterr().out


def test_build_refuses_out_outside_the_fixture_folder(monkeypatch, tmp_path):
    asked = []
    monkeypatch.setattr(fixture, "ask", lambda request: asked.append(request))
    with pytest.raises(SystemExit):
        fixture.build(tmp_path / "fixture.prproj")
    with pytest.raises(SystemExit):
        fixture.build(fixture.FIXTURE_DIR / ".." / "escape.prproj")
    assert asked == []


@pytest.mark.parametrize("fixture_active_first", [False, True])
def test_build_stops_when_the_active_project_is_another(monkeypatch, tmp_path, fixture_active_first):
    """After create_project, and again before save_project (another project made active mid-build)."""
    monkeypatch.setattr(fixture, "FIXTURE_DIR", tmp_path)
    out = tmp_path / "fixture.prproj"
    other = r"C:\Users\someone\their project.prproj"
    state = {"active": str(out).replace("\\", "/").upper() if fixture_active_first else other}
    asked = []

    def fake_ask(request):
        asked.append(request["command"])
        if request["command"] == "set_param":  # the last edit: another project becomes active
            state["active"] = other
        if request["command"] == "list_project":
            return {"result": {"path": state["active"], "sequences": [], "items": []}}
        if request["command"] == "read_timeline":
            return {"result": {"tracks": []}}
        return {"result": {}}

    monkeypatch.setattr(fixture, "ask", fake_ask)
    monkeypatch.setattr(fixture, "ready_media", lambda media: [Path("a.mp4"), Path("b.mp4")])
    with pytest.raises(SystemExit):
        fixture.build(out)
    assert asked[-1] == "list_project" and "save_project" not in asked
    assert ("place_media" in asked) == fixture_active_first
