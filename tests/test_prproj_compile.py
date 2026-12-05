"""Tests for cutdeck.prproj_compile — offline .prproj sequence compiler."""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

from cutdeck.prproj_compile import compile_sequence, verify_compiled
from cutdeck.prproj_reader import PPRO_TICKS_PER_SECOND, read_project

SRC = Path(__file__).resolve().parent.parent / "test_projects" / "probe.prproj"
MEDIA = r"C:\Users\Public\Documents\Adobe\Premiere Pro\26.0\Sample Media\Sample Media Clip 1.mp4"
pytestmark = pytest.mark.skipif(not SRC.exists(), reason="probe.prproj is a committed fixture")


def _ticks(seconds: float) -> str:
    return str(round(seconds * PPRO_TICKS_PER_SECOND))


def _seq(path: Path, name: str) -> dict:
    return next(s for s in read_project(path)["sequences"] if s["name"] == name)


def test_compile_multitrack_linked_assembly_and_preserves_other_sequences(tmp_path):
    dst = tmp_path / "compiled.prproj"
    spec = {
        "seed_sequence": "Sequence 01",
        "name": "Compiled & Ready",
        "items": [
            {"media": MEDIA, "in_ticks": _ticks(1.0), "out_ticks": _ticks(3.0), "at_ticks": "0", "v": 0, "a": 0},
            {"media": "Sample Media Clip 1.mp4", "in_ticks": _ticks(5.0), "out_ticks": _ticks(7.5), "at_ticks": _ticks(2.0), "v": 0, "a": 0},
            {"media": MEDIA, "in_ticks": _ticks(10.0), "out_ticks": _ticks(12.0), "at_ticks": _ticks(4.5), "v": 0, "a": 0},
            # V2 video-only cover
            {"media": MEDIA, "in_ticks": _ticks(15.0), "out_ticks": _ticks(16.5), "at_ticks": _ticks(1.5), "v": 1, "a": None},
            # A2 audio-only bed
            {"media": MEDIA, "in_ticks": _ticks(0.0), "out_ticks": _ticks(6.5), "at_ticks": "0", "v": None, "a": 1},
        ],
    }
    res = compile_sequence(SRC, dst, spec, verify=True)
    assert res["name"] == "Compiled & Ready"
    assert res["video_clips"] == 4
    assert res["audio_clips"] == 4
    assert res["links"] == 3
    assert res["duration_ticks"] == int(_ticks(6.5))
    assert verify_compiled(SRC, dst, spec, name="Compiled & Ready") == []

    before_seqs = read_project(SRC)["sequences"]
    after_seqs = read_project(dst)["sequences"]
    assert [s["name"] for s in after_seqs] == ["Compiled & Ready", "Sequence 02", "Sequence 03", "Sequence 04"]
    assert after_seqs[1:] == before_seqs[1:]

    compiled = after_seqs[0]
    assert compiled["guid"] != before_seqs[0]["guid"]
    v1 = compiled["video_tracks"][0]["clips"]
    a1 = compiled["audio_tracks"][0]["clips"]
    assert len(v1) == 3 and len(a1) == 3
    for clip in v1 + a1:
        assert "unlinked" not in clip
    assert compiled["video_tracks"][1]["clips"][0]["unlinked"] is True
    assert compiled["audio_tracks"][1]["clips"][0]["unlinked"] is True
    assert compiled["video_tracks"][2]["clips"] == []


def test_compile_like_clones_graphic_text_and_motion_clips(tmp_path):
    dst = tmp_path / "like.prproj"
    spec = {
        "seed_sequence": "Sequence 02",
        "name": "Like Test",
        "items": [
            # Graphic/Text clip from Sequence 01 V1 clip 2 ("hi")
            {
                "like": {"sequence": "Sequence 01", "track": 1, "clip": 2},
                "in_ticks": _ticks(3600.0),
                "out_ticks": _ticks(3602.0),
                "at_ticks": _ticks(0.0),
                "v": 0,
                "a": None,
                "name": "Title 1",
            },
            # Motion clip from Sequence 04 V2 clip 1
            {
                "like": {"sequence": "Sequence 04", "track": 2, "clip": 1},
                "in_ticks": _ticks(0.0),
                "out_ticks": _ticks(3.0),
                "at_ticks": _ticks(1.0),
                "v": 1,
                "a": None,
            },
        ],
    }
    compile_sequence(SRC, dst, spec, verify=True)
    seq = _seq(dst, "Like Test")
    title = seq["video_tracks"][0]["clips"][0]
    assert title["name"] == "Title 1"
    assert title["effects"][0]["match_name"] == "AE.ADBE Text"
    assert title["effects"][0]["text"]["text"] == "hi"
    motion_clip = seq["video_tracks"][1]["clips"][0]
    motion = next(e for e in motion_clip["effects"] if e["match_name"] == "AE.ADBE Motion")["params"]
    assert motion["scale"]["value"] == pytest.approx(50.0)


def test_compile_disabled_roundtrip_both_directions(tmp_path):
    dst = tmp_path / "disabled.prproj"
    spec = {
        "seed_sequence": "Sequence 01",
        "name": "Disabled Test",
        "items": [
            # Sequence 01 V1 clip 1 is enabled; disable it
            {"media": MEDIA, "in_ticks": _ticks(0.0), "out_ticks": _ticks(2.0), "at_ticks": "0", "v": 0, "a": 0, "disabled": True},
            # Sequence 01 V1 clip 3 is disabled ("Hello" Graphic); enable it
            {"like": {"sequence": "Sequence 01", "track": 1, "clip": 3}, "in_ticks": _ticks(3600.0), "out_ticks": _ticks(3602.0), "at_ticks": _ticks(2.0), "v": 0, "a": None, "disabled": False},
        ],
    }
    compile_sequence(SRC, dst, spec, verify=True)
    v1 = _seq(dst, "Disabled Test")["video_tracks"][0]["clips"]
    a1 = _seq(dst, "Disabled Test")["audio_tracks"][0]["clips"]
    assert v1[0]["disabled"] is True
    assert a1[0]["disabled"] is True
    assert v1[1]["disabled"] is False


def test_compile_motion_overrides_on_explicit_and_default_motion_clips(tmp_path):
    dst = tmp_path / "motion.prproj"
    spec = {
        "seed_sequence": "Sequence 04",
        "name": "Motion Test",
        "items": [
            # DefaultMotion clip (Sample Media Clip 1.mp4 has DefaultMotion=true in Sequence 01 V1)
            {
                "media": MEDIA,
                "in_ticks": _ticks(0.0),
                "out_ticks": _ticks(2.0),
                "at_ticks": "0",
                "v": 0,
                "a": None,
                "motion": {"scale": 137.25, "crop_left": 2.0, "position": [0.25, 0.75]},
            },
            # Explicit AE.ADBE Motion clip (Sequence 04 V2 clip 1)
            {
                "like": {"sequence": "Sequence 04", "track": 2, "clip": 1},
                "in_ticks": _ticks(0.0),
                "out_ticks": _ticks(2.0),
                "at_ticks": _ticks(2.0),
                "v": 1,
                "a": None,
                "motion": {"scale": 120.0, "crop_left": 5.0},
            },
        ],
    }
    compile_sequence(SRC, dst, spec, verify=True)
    seq = _seq(dst, "Motion Test")
    m0 = next(e for e in seq["video_tracks"][0]["clips"][0]["effects"] if e["match_name"] == "AE.ADBE Motion")["params"]
    assert m0["scale"]["value"] == pytest.approx(137.25)
    assert m0["crop_left"]["value"] == pytest.approx(2.0)
    assert m0["position"]["value"] == pytest.approx([0.25, 0.75])
    # Unspecified defaults on a DefaultMotion expansion remain at fresh defaults
    assert m0["rotation"]["value"] == pytest.approx(0.0)
    assert m0["uniform"]["value"] is True

    m1 = next(e for e in seq["video_tracks"][1]["clips"][0]["effects"] if e["match_name"] == "AE.ADBE Motion")["params"]
    assert m1["scale"]["value"] == pytest.approx(120.0)
    assert m1["crop_left"]["value"] == pytest.approx(5.0)
    # Preserved existing non-default rotation on Sequence 04 V2 clip 1
    assert m1["rotation"]["value"] == pytest.approx(15.0)


def test_compile_grafts_effects_from_template_clip(tmp_path):
    dst = tmp_path / "graft.prproj"
    spec = {
        "seed_sequence": "Sequence 01",
        "name": "Graft Test",
        "items": [
            {
                "media": MEDIA,
                "in_ticks": _ticks(0.0),
                "out_ticks": _ticks(2.0),
                "at_ticks": "0",
                "v": 0,
                "a": None,
                "effects": [
                    {"match_name": "AE.ADBE Opacity", "from_sequence": "Sequence 04", "from_track": 2, "from_clip": 1}
                ],
            }
        ],
    }
    compile_sequence(SRC, dst, spec, verify=True)
    effects = _seq(dst, "Graft Test")["video_tracks"][0]["clips"][0]["effects"]
    assert any(e["match_name"] == "AE.ADBE Opacity" for e in effects)


@pytest.mark.parametrize("bad_spec", [
    # Missing media
    {"seed_sequence": "Sequence 01", "name": "Bad", "items": [{"media": "missing.mp4", "in_ticks": "0", "out_ticks": "100", "at_ticks": "0", "v": 0, "a": None}]},
    # Out of range track
    {"seed_sequence": "Sequence 01", "name": "Bad", "items": [{"media": MEDIA, "in_ticks": "0", "out_ticks": "100", "at_ticks": "0", "v": 99, "a": None}]},
    # out <= in
    {"seed_sequence": "Sequence 01", "name": "Bad", "items": [{"media": MEDIA, "in_ticks": "100", "out_ticks": "100", "at_ticks": "0", "v": 0, "a": None}]},
    # negative at_ticks
    {"seed_sequence": "Sequence 01", "name": "Bad", "items": [{"media": MEDIA, "in_ticks": "0", "out_ticks": "100", "at_ticks": -1, "v": 0, "a": None}]},
    # missing both v and a
    {"seed_sequence": "Sequence 01", "name": "Bad", "items": [{"media": MEDIA, "in_ticks": "0", "out_ticks": "100", "at_ticks": "0", "v": None, "a": None}]},
    # video overlap
    {
        "seed_sequence": "Sequence 01",
        "name": "Bad",
        "items": [
            {"media": MEDIA, "in_ticks": "0", "out_ticks": _ticks(2.0), "at_ticks": "0", "v": 0, "a": None},
            {"media": MEDIA, "in_ticks": "0", "out_ticks": _ticks(1.0), "at_ticks": _ticks(1.5), "v": 0, "a": None},
        ],
    },
    # audio overlap
    {
        "seed_sequence": "Sequence 01",
        "name": "Bad",
        "items": [
            {"media": MEDIA, "in_ticks": "0", "out_ticks": _ticks(2.0), "at_ticks": "0", "v": None, "a": 0},
            {"media": MEDIA, "in_ticks": "0", "out_ticks": _ticks(1.0), "at_ticks": _ticks(1.0), "v": None, "a": 0},
        ],
    },
])
def test_compile_refuses_invalid_specs(tmp_path, bad_spec):
    with pytest.raises(ValueError):
        compile_sequence(SRC, tmp_path / "x.prproj", bad_spec)


VOLUME_SRC = SRC.parent.parent / "docs" / "research" / "premiere-goldens" / "pairs" / "keys-increase-clip-volume" / "after.prproj"


def test_compile_sets_audio_level_from_a_clip_that_has_one(tmp_path):
    # Of the two audio clips of verify-clip, only the one in "fixture simple" has a Volume Level (0.1995).
    dst = tmp_path / "levels.prproj"
    spec = {"seed_sequence": "fixture layered", "name": "Levelled", "items": [
        {"media": "verify-clip-1080x1920-30fps.mp4", "in_ticks": "0", "out_ticks": _ticks(2.0), "at_ticks": "0",
         "v": None, "a": 0, "level": 0.00398},
        {"media": "verify-clip-1080x1920-30fps.mp4", "in_ticks": "0", "out_ticks": _ticks(2.0), "at_ticks": _ticks(2.0),
         "v": None, "a": 0, "level": 0.0447},
    ]}
    compile_sequence(VOLUME_SRC, dst, spec, verify=True)
    a1 = _seq(dst, "Levelled")["audio_tracks"][0]["clips"]
    assert [e["params"]["Level"]["value"] for c in a1 for e in c["effects"] if "Level" in (e.get("params") or {})] \
        == pytest.approx([0.00398, 0.0447], abs=1e-9)
    source = _seq(VOLUME_SRC, "fixture simple")["audio_tracks"][0]["clips"][0]["effects"][0]
    assert _seq(dst, "fixture simple")["audio_tracks"][0]["clips"][0]["effects"][0] == source


def test_compile_level_skips_a_first_clip_without_volume(tmp_path):
    # Move verify-clip's unlevelled clip (121) ahead of the levelled one (117) in the file.
    import gzip
    import re
    xml = gzip.decompress(VOLUME_SRC.read_bytes()).decode("utf-8")
    item = lambda oid: re.search(rf'\t<AudioClipTrackItem ObjectID="{oid}"[\s\S]*?</AudioClipTrackItem>\n', xml).group(0)
    first, unlevelled = item(117), item(121)
    xml = xml.replace(unlevelled, "").replace(first, unlevelled + first)
    src = tmp_path / "reordered.prproj"
    src.write_bytes(gzip.compress(xml.encode("utf-8")))
    spec = {"seed_sequence": "fixture layered", "name": "Levelled", "items": [
        {"media": "verify-clip-1080x1920-30fps.mp4", "in_ticks": "0", "out_ticks": _ticks(2.0), "at_ticks": "0",
         "v": None, "a": 0, "level": 0.0112}]}
    compile_sequence(src, tmp_path / "out.prproj", spec, verify=True)


def test_compile_refuses_a_level_when_no_clip_of_the_media_has_one(tmp_path):
    spec = {"seed_sequence": "Sequence 01", "name": "Bad", "items": [
        {"media": MEDIA, "in_ticks": "0", "out_ticks": _ticks(1.0), "at_ticks": "0", "v": None, "a": 0, "level": 0.1}]}
    with pytest.raises(ValueError, match="Volume Level"):
        compile_sequence(SRC, tmp_path / "x.prproj", spec)


def test_compile_cli_verify_smoke(tmp_path):
    spec_path = tmp_path / "spec.json"
    dst_path = tmp_path / "cli_out.prproj"
    spec_path.write_text(json.dumps({
        "seed_sequence": "Sequence 01",
        "name": "CLI Smoke",
        "items": [
            {"media": MEDIA, "in_ticks": _ticks(0.0), "out_ticks": _ticks(2.0), "at_ticks": "0", "v": 0, "a": 0},
        ],
    }), encoding="utf-8")
    proc = subprocess.run(
        [sys.executable, "-m", "cutdeck.prproj_compile", str(SRC), str(dst_path), "--spec", str(spec_path), "--verify"],
        cwd=SRC.parent.parent,
        capture_output=True,
        text=True,
        check=True,
    )
    payload = json.loads(proc.stdout)
    assert payload["name"] == "CLI Smoke"
    assert payload["video_clips"] == 1
    assert payload["audio_clips"] == 1
    assert payload["links"] == 1


def test_compile_sequence_command_prepare_validates_args(tmp_path):
    from cutdeck import driver_commands

    prepare = driver_commands.COMMANDS["compile_sequence"].prepare
    valid = {
        "seed_sequence": "Sequence 01",
        "name": "Compiled",
        "items": [{"media": MEDIA, "in_ticks": "0", "out_ticks": _ticks(1.0), "at_ticks": "0", "v": 0, "a": None}],
        "src": str(SRC),
    }
    prepared = prepare(valid, None)
    assert prepared == {**valid, "save": False, "open": False}

    for bad in (
        {**valid, "name": "Sequence 01"},
        {**valid, "src": "relative.prproj"},
        {**valid, "src": str(tmp_path / "missing.prproj")},
        {**valid, "save": "yes"},
        {**valid, "open": "no"},
        {**valid, "items": "not-a-list"},
    ):
        with pytest.raises(ValueError):
            prepare(bad, None)


def test_compile_sequence_command_runner_imports_and_cleans_temp_file(tmp_path, monkeypatch):
    import asyncio
    import shutil
    from cutdeck import compiled_routes, driver_commands, prproj_donor

    monkeypatch.setattr(compiled_routes, "BACKUP_DIR", tmp_path / "_backups")
    proj_copy = tmp_path / "proj.prproj"
    shutil.copyfile(SRC, proj_copy)

    cmd = driver_commands.COMMANDS["compile_sequence"]
    calls = []
    seen_donor = {}

    async def fake_premiere(name, args):
        calls.append((name, args))
        if name == "duplicate_sequence":
            res = prproj_donor.write_donor(proj_copy, proj_copy, sequence=args["sequence_name"], name=args["result_name"])
            return {"name": res["name"], "sequence_id": res["sequence_id"]}
        if name == "save_project":
            return {"path": rf"\\?\{proj_copy}", "saved": True}
        if name == "close_project":
            return {"closed": True, "path": str(proj_copy)}
        if name == "open_project":
            return {"opened": True, "path": args["path"]}
        if name == "import_sequences":
            donor = Path(args["path"])
            seen_donor["path"] = donor
            seen_donor["existed_during_import"] = donor.is_file()
            seen_donor["seq_names"] = [s["name"] for s in read_project(donor)["sequences"]]
            return {"imported": ["Compiled Cmd"]}
        if name == "open_sequence":
            return {"opened": args["sequence"]}
        raise AssertionError(f"unexpected call {name}")

    items = [{"media": MEDIA, "in_ticks": "0", "out_ticks": _ticks(1.5), "at_ticks": "0", "v": 0, "a": 0}]

    # 1. Explicit external src: only import_sequences is called (never list_project or save_project).
    args1 = cmd.prepare({"seed_sequence": "Sequence 01", "name": "Compiled Cmd", "items": items, "src": str(SRC)}, None)
    res1 = asyncio.run(cmd.run(args1, fake_premiere))
    assert [c[0] for c in calls] == ["import_sequences"]
    assert seen_donor["existed_during_import"] is True
    assert "Compiled Cmd" in seen_donor["seq_names"]
    assert not seen_donor["path"].exists()
    assert res1["imported"] == {"imported": ["Compiled Cmd"]}
    assert res1["opened"] is False

    # 2. Omitted src (open project) with open=True: duplicate -> save -> close -> open -> open_sequence (no import_sequences).
    calls.clear()
    args2 = cmd.prepare({"seed_sequence": "Sequence 01", "name": "Compiled Cmd", "items": items, "open": True}, None)
    res2 = asyncio.run(cmd.run(args2, fake_premiere))
    assert [c[0] for c in calls] == ["duplicate_sequence", "save_project", "close_project", "open_project", "open_sequence"]
    assert res2["opened"] is True
    assert any(s["name"] == "Compiled Cmd" for s in read_project(proj_copy)["sequences"])


def test_index_object_spans_handles_nested_same_tags_and_duplicates():
    from xml.etree import ElementTree as ET
    from cutdeck.prproj_compile import _Compiler, _index_object_spans

    xml = (
        '<PremiereData Version="3">\n'
        '\t<Track ObjectID="1"><Track><Track/></Track><Items><Track ObjectRef="9"/></Items></Track>\n'
        '\t<Leaf ObjectID="2" />\n'
        '\t<Dup ObjectID="3">a</Dup>\n'
        '\t<Dup ObjectID="3">b</Dup>\n'
        '\t<Sequence ObjectUID="u1"><Name>S</Name></Sequence>\n'
        '</PremiereData>'
    )
    oid_spans, uid_spans = _index_object_spans(xml)
    assert xml[slice(*oid_spans[("Track", "1")])] == '<Track ObjectID="1"><Track><Track/></Track><Items><Track ObjectRef="9"/></Items></Track>'
    assert xml[slice(*oid_spans[("Leaf", "2")])] == '<Leaf ObjectID="2" />'
    assert xml[slice(*uid_spans[("Sequence", "u1")])] == '<Sequence ObjectUID="u1"><Name>S</Name></Sequence>'
    comp = _Compiler.from_xml(xml)
    with pytest.raises(ValueError, match="found >1"):
        comp.object_text(ET.Element("Dup", {"ObjectID": "3"}))
    with pytest.raises(ValueError, match="found 0"):
        comp.object_text(ET.Element("Leaf", {"ObjectID": "999"}))

