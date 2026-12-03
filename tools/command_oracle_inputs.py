"""Inputs for tools/command_oracle.py: one valid seed per command, the accepted inputs the logs and
tests gave, and each of them mutated one key at a time (dropped, an unknown key added, every value
of a fixed pool, one level into list items and nested objects).

    python tools/command_oracle_inputs.py FILES_DIR --accepted r.json --known in_log.jsonl ... > in_gen.jsonl

FILES_DIR gets the real files the disk checks need (.prproj, .epr, .sqpreset, .srt, media, a
.mogrt); both oracle sides read the same ones.
"""
from __future__ import annotations

import argparse
import json
import sys
import zipfile
from pathlib import Path

T = "254016000000"


def make_files(d: Path) -> dict:
    d.mkdir(parents=True, exist_ok=True)
    files = {}
    for name in ("proj.prproj", "preset.epr", "preset.sqpreset", "subs.srt", "cam1.mp4", "cam2.mp4", "clip.wav"):
        (d / name).write_bytes(b"x")
        files[name] = str((d / name).resolve())
    mogrt = d / "title.mogrt"
    with zipfile.ZipFile(mogrt, "w") as z:
        z.writestr("definition.json", json.dumps({"capsuleID": "id", "clientControls": [
            {"type": 6, "uiName": {"strDB": [{"localeString": "en_US", "str": "Title"}]},
             "value": {"strDB": [{"localeString": "en_US", "str": "Old"}]}}],
            "sourceInfoLocalized": {"en_US": {"capsuleparams": {"capParams": [
                {"capPropUIName": "Title", "capPropDefault": "Old"}]}}}}))
        z.writestr("project.aegraphic", b"\x00")
    files["title.mogrt"] = str(mogrt.resolve())
    files["new.prproj"] = str((d / "new.prproj").resolve())
    files["out.mp4"] = str((d / "out.mp4").resolve())
    return files


JOBS = {  # job_id -> how apply_cuts should see it; written to <files_dir>/jobs, pass that as the oracle's --jobs
    "a" * 32: ("cut", "ready", {"ticks_per_frame": "8467200000", "cuts_frames": [[0, 10]]}),
    "b" * 32: ("cut", "running", {"ticks_per_frame": "8467200000", "cuts_frames": [[0, 10]]}),
    "c" * 32: ("cut", "ready", {}),
    "d" * 32: ("asr", "ready", {"ticks_per_frame": "8467200000", "cuts_frames": [[0, 10]]}),
}


def make_jobs(d: Path) -> None:
    for job_id, (job_type, state, cuts) in JOBS.items():
        (d / "jobs" / job_id).mkdir(parents=True, exist_ok=True)
        (d / "jobs" / job_id / "job.json").write_text(json.dumps(
            {"job_id": job_id, "job_type": job_type, "state": state, "cuts": cuts,
             "context": {"sequence_id": "s", "sequence_name": "S"}}), encoding="utf-8")


def seeds(f: dict) -> dict:
    guid = "0f8fad5b-d9cb-469f-a165-70867728950e"
    item = {"id": "a", "media": f["cam1.mp4"], "in_ticks": "0", "out_ticks": T, "at_ticks": "0", "v": 0, "a": 0}
    return {
        "read_sequence": {}, "read_audio_range": {}, "inspect_selection": {}, "reload_panel": {},
        "list_effects": {}, "save_project": {}, "screenshot": {},
        "apply_cuts": {"job_id": "5d310a0178cc4a86b0ddb1d05c3415a0"},
        "add_markers": {"markers": [{"start_s": 1.5, "duration_s": 0, "name": "n", "comment": "c"}]},
        "run_probe": {"probe": "timing"},
        "build_sequence": {"project": f["proj.prproj"], "base": "B", "name": "N", "items": [item], "save": False,
                           "options": {"disable_tracks": {"video": [1]}, "mark_whole": True, "media_from": ["S"]}},
        "build_sequence_into": {"project": f["proj.prproj"], "base": "B", "name": "B", "items": [], "options": {
            "into": True, "settings_from": "S", "steps": [
                {"op": "clone", "from_ticks": "0", "to_ticks": T, "dt_ticks": "-5", "v_offset": 1,
                 "tracks": {"video": [0], "audio": [1]}, "ranges": [{"from_ticks": "0", "to_ticks": "9", "dt_ticks": "3"}]},
                {"op": "trim", "from_ticks": "0", "to_ticks": T, "end_ticks": "7"}],
            "restyle": [{"kind": "video", "track": 1, "from_ticks": "0", "to_ticks": T, "enabled": False,
                         "motion": {"scale": 50}}]}},
        "cut_copy": {"sequence_name": "S", "result_name": "R",
                     "cuts": {"ticks_per_frame": "8475667200", "cuts_frames": [[0, 10], [20, 30]]}},
        "create_sequence": {"name": "N", "preset_path": f["preset.sqpreset"]},
        "duplicate_sequence": {"sequence_name": "S", "result_name": "R", "empty": True},
        "export_sequence": {"output_file": f["out.mp4"], "preset_file": f["preset.epr"], "queue": "ame",
                            "sequence_name": "S", "start": False},
        "read_timeline": {"sequence": "S", "effects": "names", "tracks": ["V1", "A2"], "from_ticks": "0",
                          "to_ticks": T, "kind": "audio"},
        "list_project": {"depth": 3}, "open_sequence": {"sequence": "S"},
        "remove_rough_cuts": {"sequences": ["a", "b"]}, "remove_sequences": {"sequences": ["a"]},
        "set_playhead": {"ticks": T, "sequence": "S"},
        "set_in_out": {"in_ticks": "0", "out_ticks": T, "sequence": "S"},
        "make_subsequence": {"in_ticks": "0", "out_ticks": T, "sequence": "S", "result_name": "R"},
        "remove_piece": {"name": "S 0.000-1.000s (CutDeck piece)"},
        "select_clips": {"clips": ["V1@0", "A1@0"], "sequence": "S"},
        "edit_clips": {"edits": [{"clip": "V1@0", "op": "move", "dt_ticks": "-5"},
                                 {"clip": "V2@0", "op": "rename", "name": "x"},
                                 {"clip": "A1@0", "op": "remove", "ripple": True}], "sequence": "S"},
        "place_media": {"at_ticks": "0", "v": 1, "a": 0, "media": f["cam1.mp4"], "mode": "insert", "sequence": "S"},
        "place_text": {"template": f["title.mogrt"], "texts": {"0": "สวัสดี"}, "at_ticks": "0", "v": 2, "a": 0,
                       "styles": {"Title": {"size": 80}}, "sequence": "S"},
        "add_effect": {"clips": ["V1@0"], "effect": "AE.ADBE Gaussian Blur 2", "sequence": "S"},
        "set_param": {"clip": "V1@0", "component": 1, "param": 0, "value": [0.5, 0.5], "at_ticks": "0", "sequence": "S"},
        "add_transition": {"clips": ["V1@0"], "transition": "AE.ADBE Cross Dissolve New", "duration_ticks": T,
                           "at_start": True, "single_sided": True, "sequence": "S"},
        "set_transition": {"clips": ["V1@0"], "transition": "AE.ADBE Cross Dissolve New", "alignment": 2},
        "remove_markers": {"starts_ticks": ["0", T], "sequence": "S"},
        "import_files": {"paths": [f["cam1.mp4"], f["clip.wav"]]},
        "add_subclip": {"media": f["cam1.mp4"], "name": "sub", "start_ticks": "0", "end_ticks": T,
                        "hard_boundaries": True, "video": True, "audio": False},
        "make_subclip": {"media": f["cam1.mp4"], "name": "sub", "start_ticks": "0", "end_ticks": T},
        "finish_multicam": {"created": "MC", "name": "Cam", "edit_sequence": "E"},
        "import_sequences": {"path": f["proj.prproj"], "sequence_ids": [guid]},
        "create_project": {"path": f["new.prproj"]},
        "export_frame": {"ticks": T, "sequence": "S", "format": "png", "scale": 0.5},
        "rough_cut": {"preset": "aggressive", "speech_protection": False, "apply": False, "audio_track": 0,
                      "sequence": "S", "in_ticks": "0", "out_ticks": T},
        "timeline_transcript": {"sequence": "S", "track": "A1", "query": "x", "from_ticks": "0", "to_ticks": T,
                                "offset": 5, "limit": 10},
        "cut_words": {"result_name": "R", "remove": [{"text": "a", "occurrence": 2}, {"from_ticks": "0", "to_ticks": T}],
                      "sequence": "S", "track": "A1", "keep_ms": 100},
        "clean_speech": {"result_name": "R", "apply": True, "kinds": ["filler", "repeat"], "cut_restarts": True, "source_gaps": False,
                         "sequence": "S", "track": "A2", "keep_ms": 0},
        "plan_pieces": {"keep": [{"text": "a"}, {"from_ticks": "0", "to_ticks": T}], "sequence": "S", "track": "A1",
                        "pad_ms": 10, "pad_in_ms": 20, "wordless_ms": 30},
        "keep_words": {"result_name": "R", "keep": [{"text": "a", "occurrence": 1}], "sequence": "S", "track": "A1",
                       "pad_ms": 10, "pad_in_ms": 20, "wordless_ms": 30},
        "paste_from": {"source": "S", "in_ticks": "0", "out_ticks": T, "target": "T", "at_ticks": "0", "v_offset": 1,
                       "keep_piece": True, "per_piece_reason": "why"},
        "paste_pieces": {"source": "S", "target": "T", "pieces": [{"from_ticks": "0", "to_ticks": T}],
                         "template": "P", "at_ticks": "0"},
        "arrange": {"sequence": "S", "result_name": "R",
                    "blocks": [{"from_ticks": T, "to_ticks": T + "0"}, {"from_ticks": "0", "to_ticks": T}]},
        "list_key_commands": {"query": "razor"}, "list_menu": {"query": "Edit"},
        "key_command": {"command": "cmd.edit.rippledelete", "focus": "timeline", "sequence": "S"},
        "menu_command": {"path": "Edit > Undo", "focus": None},
        "set_speed": {"clips": ["V1@0"], "speed": 50, "reverse": True, "ripple": False, "sequence": "S"},
        "set_transition_setting": {"track": "V1", "at_ticks": "0", "setting": " Ease In ", "value": 50, "sequence": "S"},
        "create_multicam": {"media": [f["cam1.mp4"], f["cam2.mp4"]], "name": "MC", "edit_sequence": "E"},
        "multicam_cut": {"sequence": "S", "cuts": [{"at_ticks": "0", "camera": 1}, {"at_ticks": T, "camera": 2}],
                         "track": "V2"},
        "paste_attributes": {"source": "V1@0", "clips": ["V1@0", "V2@0"], "sequence": "S"},
        "edit_text": {"clip": "V2@0", "text": "สวัสดี", "at_ticks": "0", "sequence": "S"},
        "srt_subtitles": {"sequence": "S", "srt": f["subs.srt"], "track": 5, "style": 0, "position": [0.5, -0.04],
                          "scale": 112.5, "upgrade": True},
        "hks_handover": {"sequence": "S", "body_from": 12, "show_end": 300.5, "answers": {"r1": "yes"},
                         "overrides": {"g1": "reason"}, "by": "agent"},
        "hks_status": {"mark_baseline": True},
        "native_list_commands": {"offset": 0, "limit": 500},
        "native_command": {"context": "global", "command": "cmd.edit.undo", "focus": None, "sequence": "S"},
        "native_mixer": {"channel": 2, "fader": -6},
        "native_lumetri": {"parameter": "Lumetri.Basic.Exposure", "delta": 0.5},
        "native_transport": {"action": "jog", "ticks": 10, "ticks_per_revolution": 100},
        "dialog": {"path": "Sequence > Add Tracks...", "fields": {"Add video tracks > Amount": 1}, "sequence": "S"},
        "compile_sequence": {"seed_sequence": "S", "name": "N", "items": [item], "src": f["proj.prproj"],
                             "save": False, "open": True},
    }


def pool(f: dict) -> list:
    return [None, True, False, 0, -1, 1, 2, 16, 17, 32, 33, 50, 51, 200, 201, 500, 501, 1000, 1001, 2000, 2001, 1.5, 0.05, "", " ", "x", "V1", "A1", "V1@0", "V9@" + T, "0",
            "-5", T, "jpg", "names", "timeline", "Edit > Undo", "Sequence > Add Tracks...", [], ["x"], ["V1@0"],
            ["V1", "A2"], [1, 2], [0.5, 0.5], [0.1, 0.2, 0.3, 1], [[0, 1]], [-1.5, 0], [2.5, 0], [-1, 2], "x" * 200, "x" * 201, {}, {"0": "t"}, {"video": [0]},
            "relative/file.mp4", f["proj.prproj"], f["preset.epr"], f["preset.sqpreset"], f["subs.srt"],
            f["cam1.mp4"], f["title.mogrt"], f["new.prproj"], "C:/no/such/file.prproj", "C:/no/such/x.mp4", *JOBS]


def _variants(value, values: list, depth: int = 0):
    """Every one-place change inside `value`: each key dropped or set to each pool value, inside
    nested objects and the first item of a list of objects, and each list cut to its limits."""
    if isinstance(value, dict):
        for k, v in value.items():
            yield {x: y for x, y in value.items() if x != k}
            for p in values:
                yield {**value, k: p}
            if depth < 4 and k != "fields":
                for w in _variants(v, values, depth + 1):
                    yield {**value, k: w}
    elif isinstance(value, list) and value:
        for n in (1, 2, 16, 17, 50, 51, 200, 201, 500, 501, 5000, 5001):  # length limits and one past each
            yield (value * n)[:n]
        if isinstance(value[0], dict):
            for w in _variants(value[0], values, depth + 1):
                yield [w, *value[1:]]


def mutations(args: dict, values: list):
    yield {**args, "unknown_key": 1}
    yield from _variants(args, values)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("files_dir", type=Path)
    ap.add_argument("--accepted", type=Path, nargs="*", default=[], help="oracle-fed input files: their seeds too")
    args = ap.parse_args()
    f = make_files(args.files_dir)
    make_jobs(args.files_dir)
    values = pool(f)
    base = [(c.removesuffix("_into"), a, "seed") for c, a in seeds(f).items()]
    for path in args.accepted:  # up to 3 inputs per command with distinct key sets
        keysets = {}
        for line in path.open(encoding="utf-8"):
            r = json.loads(line)
            if isinstance(r["args"], dict):
                keysets.setdefault(r["command"], {}).setdefault(tuple(sorted(r["args"])), r["args"])
        for c, ks in keysets.items():
            base += [(c, a, "known") for a in list(ks.values())[:3]]
    seen = set()
    out = sys.stdout
    for command, seed, _ in base:
        for a in [seed, *mutations(seed, values), None, [], "x"]:
            key = json.dumps([command, a], sort_keys=True, ensure_ascii=False)
            if key not in seen:
                seen.add(key)
                out.write(json.dumps({"command": command, "args": a, "source": "generated"}, ensure_ascii=False) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
