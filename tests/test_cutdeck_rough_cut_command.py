"""`rough_cut`: one command for an agent's whole Rough Cut (read the range, analyse, cut a copy),
run through the real helper with a fake panel and a stubbed analysis child. Presets are the
entries of cutdeck/rough_cut_presets.yaml, nothing else."""
import asyncio
import json
import sys
import uuid
from pathlib import Path

import pytest

from cutdeck import helper
from cutdeck.driver_commands import COMMANDS
from cutdeck.helper import Jobs
from cutdeck.commands.rough_cut import ROOT, presets

_CAPTURE = {"context": {"project_id": "project", "sequence_id": "sequence", "sequence_name": "Live",
                        "in_ticks": "0", "out_ticks": "30", "end_ticks": "300", "ticks_per_frame": "1",
                        "audio_track_count": 1, "project_path": "C:/p/live.prproj"},
            "sequence": {"ticks_per_frame": "1", "end_ticks": "300", "audio_tracks": [
                {"enabled": True, "clips": [{"path": "C:/media/clip.wav", "enabled": True,
                                             "start_ticks": "0", "in_ticks": "0", "out_ticks": "300"}]}]}}
_APPLIED = {"cuts": 1, "removed_seconds": 0.3, "splits": 0, "undo_steps": 4, "name": "Live — CutDeck 1234"}


def _helper(tmp_path, monkeypatch, frames=((10, 20),)):
    """A real Jobs whose panel answers from a script and whose analysis child writes `frames`."""
    monkeypatch.setattr(helper, "check_reference_audio",
                        lambda *_: {"track": 0, "clip_count": 1, "files": ["clip.wav"]})
    real_exec, children, panel = asyncio.create_subprocess_exec, [], []
    write = ("import json, sys; json.dump({'cuts_frames': json.loads(sys.argv[2]), 'ticks_per_frame': '8467200000',"
             " 'sequence_duration_frames': 300, 'report': {'cuts_applied': 1}}, open(sys.argv[1], 'w'))")

    async def stub_exec(*args, **kwargs):
        children.append(args)
        return await real_exec(sys.executable, "-c", write, args[args.index("--cuts-json") + 1],
                               json.dumps([list(f) for f in frames]), **kwargs)

    monkeypatch.setattr(asyncio, "create_subprocess_exec", stub_exec)
    proj_file = tmp_path / "live.prproj"
    proj_file.parent.mkdir(parents=True, exist_ok=True)
    proj_file.write_bytes(b"stub")
    sliced_calls = []

    def stub_slice_cuts(src, dst, **kwargs):
        sliced_calls.append(kwargs)
        Path(dst).write_bytes(b"donor")
        return {"sequence_id": str(uuid.uuid4()), "name": kwargs["result_name"], "cuts": 1,
                "removed_seconds": 0.3, "splits": 0}

    monkeypatch.setattr("cutdeck.compiled_routes.prproj_slice.slice_cuts", stub_slice_cuts)
    jobs = Jobs(tmp_path)

    async def call_driver(command, args):
        panel.append((command, COMMANDS[command].prepare(args, jobs._hydrated_job)))
        return {
            "read_audio_range": _CAPTURE,
            "read_sequence": {"sequence_id": "sequence", "name": "Live"},
            "save_project": {"path": str(proj_file), "saved": True},
            "import_sequences": {"imported": True},
        }.get(command, {})

    monkeypatch.setattr(jobs, "_call_driver", call_driver)
    jobs._test_sliced_calls = sliced_calls
    return jobs, panel, children


def test_one_call_reads_the_range_analyses_and_cuts_a_copy(tmp_path, monkeypatch):
    jobs, panel, children = _helper(tmp_path, monkeypatch)
    result = asyncio.run(jobs.premiere("rough_cut", {"speech_protection": False}))
    assert [c for c, _ in panel] == ["read_audio_range", "read_sequence", "save_project", "import_sequences", "open_sequence"]
    assert jobs._test_sliced_calls[0]["sequence_id"] == "sequence"
    assert jobs._test_sliced_calls[0]["cuts_frames"] == [[10, 20]]
    assert result["state"] == "applied" and result["sequence"].startswith("Live")
    assert result["applied"]["route"] == "compiled" and result["applied"]["undo_steps"] == 1
    assert result["total_cuts"] == 1 and result["removed_seconds"] == 0.3
    assert result["preset"] == "aggressive" and result["speech_protection"] is False
    assert "--asr" not in children[0]
    assert jobs.active is None


def test_apply_false_only_plans_and_names_the_job_to_apply_later(tmp_path, monkeypatch):
    jobs, panel, _ = _helper(tmp_path, monkeypatch)
    result = asyncio.run(jobs.premiere("rough_cut", {"apply": False, "speech_protection": False}))
    assert [c for c, _ in panel] == ["read_audio_range"]
    assert result["state"] == "planned" and result["total_cuts"] == 1
    assert jobs._job(result["job_id"])["state"] == "ready"  # apply_cuts job_id=... takes it from here


def test_no_silence_found_is_an_answer_not_an_error(tmp_path, monkeypatch):
    jobs, panel, _ = _helper(tmp_path, monkeypatch, frames=())
    result = asyncio.run(jobs.premiere("rough_cut", {"speech_protection": False}))
    assert result["state"] == "no_cuts" and result["total_cuts"] == 0
    assert [c for c, _ in panel] == ["read_audio_range"]


def test_a_named_sequence_and_range_are_set_before_the_read(tmp_path, monkeypatch):
    jobs, panel, _ = _helper(tmp_path, monkeypatch)
    asyncio.run(jobs.premiere("rough_cut", {"sequence": "Live", "in_ticks": "0", "out_ticks": "30",
                                            "apply": False, "speech_protection": False}))
    assert panel[:3] == [("open_sequence", {"sequence": "Live"}),
                         ("set_in_out", {"in_ticks": "0", "out_ticks": "30"}),
                         ("read_audio_range", {})]


def test_an_unknown_preset_is_refused_before_premiere_is_touched(tmp_path, monkeypatch):
    jobs, panel, _ = _helper(tmp_path, monkeypatch)
    with pytest.raises(ValueError, match="preset must be one of: .*aggressive"):
        asyncio.run(jobs.premiere("rough_cut", {"preset": "fast"}))
    assert panel == [] and jobs.jobs == {}


@pytest.mark.parametrize("name", sorted(presets()))
def test_each_preset_runs_with_its_own_overlay(tmp_path, monkeypatch, name):
    jobs, _, children = _helper(tmp_path, monkeypatch)
    asyncio.run(jobs.premiere("rough_cut", {"preset": name, "apply": False, "speech_protection": False}))
    overlay = presets()[name]["overlay"]
    args = children[0]
    if overlay is None:
        assert "--overlay" not in args
    else:
        assert Path(args[args.index("--overlay") + 1]) == ROOT / overlay


def test_every_preset_is_described_and_its_overlay_exists():
    for name, preset in presets().items():
        assert preset["description"].strip() and preset["use_when"].strip(), name
        assert preset["overlay"] is None or (ROOT / preset["overlay"]).is_file(), name
        assert name in COMMANDS["rough_cut"].doc  # `pp.py help rough_cut` lists it


def test_a_preset_added_to_the_file_works_with_no_code_change(tmp_path, monkeypatch):
    from cutdeck.commands import rough_cut
    overlay = tmp_path / "gentle.yaml"
    overlay.write_text("cut: {min_silence_ms: 800}", encoding="utf-8")
    listed = tmp_path / "presets.yaml"
    listed.write_text(rough_cut.PRESETS.read_text(encoding="utf-8")
                      + f"gentle: {{overlay: {overlay.as_posix()}, description: d, use_when: u, evidence: e}}",
                      encoding="utf-8")
    monkeypatch.setattr(rough_cut, "PRESETS", listed)
    jobs, _, children = _helper(tmp_path / "jobs", monkeypatch)
    result = asyncio.run(jobs.premiere("rough_cut", {"preset": "gentle", "apply": False, "speech_protection": False}))
    assert result["preset"] == "gentle"
    args = children[0]
    assert Path(args[args.index("--overlay") + 1]) == overlay
