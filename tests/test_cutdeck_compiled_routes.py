"""Tests for Phase 3 compiled-route dispatch (cutdeck.compiled_routes & pieces.py)."""
from __future__ import annotations

import asyncio
import shutil
from pathlib import Path

import pytest

from cutdeck import compiled_routes
from cutdeck.driver_commands import COMMANDS
from cutdeck.helper import Jobs
from cutdeck.prproj_reader import PPRO_TICKS_PER_SECOND, read_project

PROBE = Path(__file__).resolve().parent.parent / "test_projects" / "probe.prproj"
MEDIA = r"C:\Users\Public\Documents\Adobe\Premiere Pro\26.0\Sample Media\Sample Media Clip 1.mp4"
TPF = 10594584000
pytestmark = pytest.mark.skipif(not PROBE.exists(), reason="probe.prproj is a committed fixture")


def _fake_duplicate_in_prproj(proj: Path, seq_name: str, result_name: str) -> dict:
    """Simulate Premiere's duplicate_sequence + save by cloning the <Sequence> element with a fresh GUID
    while keeping the original sequence intact."""
    import gzip, re, uuid
    from xml.sax.saxutils import escape
    xml = gzip.decompress(proj.read_bytes()).decode("utf-8")
    m = re.search(rf'<Sequence\b[^>]*ObjectUID="([^"]+)"[\s\S]*?<Name>{re.escape(escape(seq_name))}</Name>[\s\S]*?</Sequence>', xml)
    assert m, f"sequence {seq_name!r} not found in {proj}"
    old_uid = m.group(1)
    new_uid = str(uuid.uuid4())
    clone = m.group(0).replace(old_uid, new_uid, 1).replace(
        f"<Name>{escape(seq_name)}</Name>", f"<Name>{escape(result_name)}</Name>", 1
    )
    out = xml.replace("</PremiereData>", f"\t{clone}\n</PremiereData>", 1)
    proj.write_bytes(gzip.compress(out.encode("utf-8"), compresslevel=1))
    return {"name": result_name, "sequence_id": new_uid}


def _panel_with_project(tmp_path, jobs, *, clip_count=5):
    tmp_path.mkdir(parents=True, exist_ok=True)
    proj = tmp_path / "proj.prproj"
    shutil.copyfile(PROBE, proj)
    seq01 = next(s for s in read_project(proj)["sequences"] if s["name"] == "Sequence 01")
    calls: list[tuple[str, dict]] = []

    async def call_driver(command: str, args: dict):
        calls.append((command, args))
        if command == "read_sequence":
            return {"name": "Sequence 01", "sequence_id": seq01["guid"]}
        if command == "duplicate_sequence":
            return _fake_duplicate_in_prproj(proj, args["sequence_name"], args["result_name"])
        if command == "remove_sequences":
            shutil.copyfile(PROBE, proj)
            return {"removed": args["sequences"]}
        if command == "save_project":
            return {"path": str(proj), "saved": True}
        if command == "close_project":
            return {"closed": True, "path": str(proj)}
        if command == "open_project":
            assert Path(args["path"]).is_file()
            read_project(args["path"])
            return {"opened": True, "path": args["path"]}
        if command == "read_timeline":
            clips = [{"id": f"V1@{i}", "start_ticks": str(i * TPF), "end_ticks": str((i + 1) * TPF)}
                     for i in range(clip_count)]
            return {"name": args.get("sequence", "Sequence 01"), "end_ticks": str(clip_count * TPF),
                    "ticks_per_frame": str(TPF), "tracks": [{"id": "V1", "clips": clips}]}
        if command == "cut_copy":
            return {"cuts": len(args["cuts"]["cuts_frames"]), "name": args["result_name"], "route": "live"}
        if command == "build_sequence":
            return {"name": args["name"], "route": "live"}
        return {}

    jobs._call_driver = call_driver
    return proj, seq01, calls


def test_apply_cuts_always_compiles_never_calls_live_driver(tmp_path, monkeypatch):
    monkeypatch.setattr(compiled_routes, "BACKUP_DIR", tmp_path / "_backups")
    jobs = Jobs(tmp_path / "jobs")
    proj, seq01, calls = _panel_with_project(tmp_path, jobs)
    job = {
        "job_id": "a" * 32,
        "job_type": "cut",
        "state": "ready",
        "result_name": "Sequence 01 Cut",
        "context": {"sequence_id": seq01["guid"], "sequence_name": "Sequence 01"},
        "cuts": {"ticks_per_frame": str(TPF), "cuts_frames": [[10, 20]]},
    }
    jobs.jobs[job["job_id"]] = job

    res = asyncio.run(jobs.premiere("apply_cuts", {"job_id": job["job_id"]}))
    assert res["route"] == "compiled"
    assert res["undo_steps"] == 0
    assert res["cuts"] == 1
    assert [c for c, _ in calls] == [
        "read_sequence", "duplicate_sequence", "save_project", "close_project", "open_project", "open_sequence",
    ]
    assert "apply_cuts" not in [c for c, _ in calls]
    assert "import_sequences" not in [c for c, _ in calls]
    assert any(s["name"] == "Sequence 01 Cut" for s in read_project(proj)["sequences"])


def test_cut_copy_auto_routes_by_cuts_and_clip_counts(tmp_path, monkeypatch):
    monkeypatch.setattr(compiled_routes, "BACKUP_DIR", tmp_path / "_backups")
    # < 50 cuts and < 300 clips -> live UXP
    jobs = Jobs(tmp_path / "j1")
    _, _, calls = _panel_with_project(tmp_path / "p1", jobs, clip_count=10)
    res_live = asyncio.run(jobs.premiere("cut_copy", {
        "sequence_name": "Sequence 01",
        "result_name": "Small Live",
        "cuts": {"ticks_per_frame": str(TPF), "cuts_frames": [[0, 10]]},
    }))
    assert res_live["route"] == "live"
    assert [c for c, _ in calls] == ["read_timeline", "cut_copy"]

    # >= 300 clips (with < 50 cuts) -> compiled in place
    jobs2 = Jobs(tmp_path / "j2")
    _, _, calls2 = _panel_with_project(tmp_path / "p2", jobs2, clip_count=compiled_routes.LIVE_MAX_CLIPS)
    res_big_clips = asyncio.run(jobs2.premiere("cut_copy", {
        "sequence_name": "Sequence 01",
        "result_name": "Big Clips",
        "cuts": {"ticks_per_frame": str(TPF), "cuts_frames": [[0, 10]]},
    }))
    assert res_big_clips["route"] == "compiled"
    assert [c for c, _ in calls2] == [
        "read_timeline", "duplicate_sequence", "save_project", "close_project", "open_project", "open_sequence",
    ]

    # >= 50 cuts -> compiled immediately (no read_timeline needed)
    jobs3 = Jobs(tmp_path / "j3")
    _, _, calls3 = _panel_with_project(tmp_path / "p3", jobs3, clip_count=5)
    many_cuts = [[i * 2, i * 2 + 1] for i in range(compiled_routes.LIVE_MAX_CUTS)]
    res_many_cuts = asyncio.run(jobs3.premiere("cut_copy", {
        "sequence_name": "Sequence 01",
        "result_name": "Many Cuts",
        "cuts": {"ticks_per_frame": str(TPF), "cuts_frames": many_cuts},
    }))
    assert res_many_cuts["route"] == "compiled"
    assert res_many_cuts["cuts"] == compiled_routes.LIVE_MAX_CUTS
    assert [c for c, _ in calls3] == [
        "duplicate_sequence", "save_project", "close_project", "open_project", "open_sequence",
    ]


def test_build_sequence_compiles_new_builds_and_falls_back_when_needed(tmp_path, monkeypatch):
    monkeypatch.setattr(compiled_routes, "BACKUP_DIR", tmp_path / "_backups")
    jobs = Jobs(tmp_path / "j_build")
    proj, _, calls = _panel_with_project(tmp_path, jobs)

    # Normal new build -> compiled in place (duplicate -> save -> close -> open)
    res = asyncio.run(jobs.premiere("build_sequence", {
        "project": str(proj),
        "base": "Sequence 01",
        "name": "Compiled Build",
        "items": [
            {"id": "c1", "media": MEDIA, "in_ticks": "0", "out_ticks": str(2 * TPF * 10),
             "at_ticks": "0", "v": 0, "a": 0},
            {"id": "c2", "like": {"kind": "video", "track": 0, "start_ticks": "16548740208000"},
             "in_ticks": str(3600 * PPRO_TICKS_PER_SECOND),
             "out_ticks": str(3602 * PPRO_TICKS_PER_SECOND),
             "at_ticks": "0", "v": 1, "a": None},
        ],
        "options": {"disable_tracks": {"video": [1]}, "mark_whole": True, "save": True},
    }))
    assert res["route"] == "compiled"
    assert res["video_clips"] == 2 and res["audio_clips"] == 1
    assert [c for c, _ in calls] == [
        "save_project", "duplicate_sequence", "save_project", "close_project", "open_project",
        "open_sequence", "set_in_out", "save_project",
    ]

    # Reset proj to clean fixture for remaining sub-cases
    shutil.copyfile(PROBE, proj)

    # into=True -> live UXP
    calls.clear()
    res_into = asyncio.run(jobs.premiere("build_sequence", {
        "project": str(proj), "base": "Sequence 01", "name": "Sequence 01", "items": [],
        "options": {"into": True, "steps": [{"op": "lift", "from_ticks": "0", "to_ticks": str(TPF)}]},
    }))
    assert res_into["route"] == "live"
    assert calls == [("build_sequence", {
        "project": str(proj), "base": "Sequence 01", "name": "Sequence 01", "items": [],
        "options": {"into": True, "steps": [{"op": "lift", "from_ticks": "0", "to_ticks": str(TPF)}]},
    })]

    # import=True or blur -> live UXP
    calls.clear()
    res_imp = asyncio.run(jobs.premiere("build_sequence", {
        "project": str(proj), "base": "Sequence 01", "name": "Live Import",
        "items": [{"id": "c1", "media": MEDIA, "in_ticks": "0", "out_ticks": str(TPF),
                   "at_ticks": "0", "v": 0, "a": None, "import": True}],
    }))
    assert res_imp["route"] == "live"

    # Missing media prototype in saved project -> clean fallback to live UXP (never closes project)
    calls.clear()
    res_missing = asyncio.run(jobs.premiere("build_sequence", {
        "project": str(proj), "base": "Sequence 01", "name": "Missing Proto",
        "items": [{"id": "c1", "media": r"C:\missing\never_placed.mp4",
                   "in_ticks": "0", "out_ticks": str(TPF), "at_ticks": "0", "v": 0, "a": None}],
    }))
    assert res_missing["route"] == "live"
    assert "close_project" not in [c for c, _ in calls]
    assert [c for c, _ in calls] == [
        "save_project", "duplicate_sequence", "save_project", "remove_sequences", "build_sequence",
    ]


def test_helper_slice_cuts_rpc_handler_writes_verified_donor_without_panel_calls(tmp_path):
    proj = tmp_path / "proj.prproj"
    shutil.copyfile(PROBE, proj)
    jobs = Jobs(tmp_path / "jobs")
    seq01 = next(s for s in read_project(proj)["sequences"] if s["name"] == "Sequence 01")
    res = asyncio.run(jobs.dispatch({
        "type": "slice_cuts",
        "project_path": str(proj),
        "sequence_id": seq01["guid"],
        "sequence_name": "Sequence 01",
        "result_name": "Panel Cut",
        "cuts": {"ticks_per_frame": str(TPF), "cuts_frames": [[0, 10]]},
    }))
    assert Path(res["donor_path"]).is_file()
    assert res["cuts"] == 1
    assert any(s["name"] == "Panel Cut" for s in read_project(res["donor_path"])["sequences"])

    # In-place stage_only + commit_prproj replaces proj atomically and keeps a backup.
    staged = asyncio.run(jobs.dispatch({
        "type": "slice_cuts",
        "project_path": str(proj),
        "sequence_id": seq01["guid"],
        "sequence_name": "Sequence 01",
        "result_name": "Sequence 01",
        "cuts": {"ticks_per_frame": str(TPF), "cuts_frames": [[0, 10]]},
        "in_place": True,
        "stage_only": True,
    }))
    assert Path(staged["staged_path"]).is_file()
    committed = asyncio.run(jobs.dispatch({
        "type": "commit_prproj",
        "project_path": str(proj),
        "staged_path": staged["staged_path"],
    }))
    assert committed["committed"] is True
    assert not Path(staged["staged_path"]).exists()
    assert Path(committed["backup_path"]).is_file()
