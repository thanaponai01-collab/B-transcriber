"""The Premiere command catalogue and coverage ledger (tools/premiere/)."""
import importlib.util
import json
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]


def _load(name: str):
    spec = importlib.util.spec_from_file_location(name, REPO / "tools" / "premiere" / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


catalogue = _load("catalogue")
ledger = _load("ledger")

MENU = """layout my_menu
{
	view menu(id:'MainMenu', isMainMenuBar:true)
	{
		menu(text:'$$$/M/Seq=&Sequence')
		{
			menu(text:'$$$/M/Seq/AddEdit=&Add Edit', idName:'cmd.sequence.razorateditline');
			separator();
			menu(text:'$$$/M/Seq/Gaps=Edit Actions (Beta)')
			{
				menu(text:'$$$/M/Seq/Close=Close Gap && Ripple', idName:'cmd.sequence.close.gaps', betafeature:'X.Y');
			}
			menu(text:'$$$/M/Seq/All=Show All', id:22003);
		}
	}
}
"""


def test_menu_paths_names_and_ids():
    items = catalogue.parse_menu(MENU)
    assert [(i["path"], i["command"]) for i in items] == [
        ("Sequence > Add Edit", "cmd.sequence.razorateditline"),
        ("Sequence > Edit Actions (Beta) > Close Gap & Ripple", "cmd.sequence.close.gaps"),
        ("Sequence > Show All", "id:22003"),
    ]
    assert items[1]["betafeature"] == "X.Y"


def test_dialog_controls_in_file_order():
    text = """view dialog(name: '$$$/D/T=Clip speed / duration', identifier:'X')
    { inline_edit_number(identifier:'clipSpeed', value: 100.00, name:'$$$/D/S=Speed:');
      checkbox(identifier:'reverse', name:'$$$/D/R=Reverse Speed'); }"""
    d = catalogue.parse_dialog(text)
    assert d["title"] == "Clip speed / duration"
    assert [(c["type"], c["identifier"], c["label"]) for c in d["controls"]] == [
        ("inline_edit_number", "clipSpeed", "Speed:"), ("checkbox", "reverse", "Reverse Speed")]


def test_a_menu_path_matches_whole_labels_only():
    paths = ["Edit > Label > G", "Sequence > Add Edit to All Tracks", "Sequence > Add Edit"]
    assert ledger.menu_refs("ran `Edit > Label > GREEN` twice", paths) == set()
    assert ledger.menu_refs("Menu `Sequence > Add Edit to All Tracks`", paths) == {"Sequence > Add Edit to All Tracks"}


def test_a_facts_row_proves_only_its_subject():
    rows = ledger.facts_rows("| Thing | Status | Detail |\n| --- | --- | --- |\n"
                             "| `cmd.a.b` key | WORKS | then `cmd.c.d` did nothing |\n")
    assert [(r["subject"], r["status"]) for r in rows] == [("`cmd.a.b` key", "WORKS")]


def test_ledger_on_disk_is_a_fresh_build():
    """The committed ledger is what the catalogue, FACTS and the frozen usage give today."""
    js, md = ledger.render(ledger.build())
    assert ledger.LEDGER.read_text(encoding="utf-8") == js, "run python tools/premiere/ledger.py"
    assert ledger.SUMMARY.read_text(encoding="utf-8") == md
    rows = json.loads(js)["commands"]
    assert rows["cmd.sequence.close.gaps"]["status"] == "DID-NOTHING"  # FACTS: Close Gap did nothing
    assert rows["cmd.file.new.bin"]["guards"] and rows["cmd.file.new.bin"]["status"] != "REFUSED-by-rule"
    assert all(r["status"] == "REFUSED-by-rule" for k, r in rows.items() if "assistant" in k)


sys.path.insert(0, str(REPO / "tools" / "premiere"))
snapshot = _load("snapshot")
replay = _load("replay")

BEFORE = {"path": "b", "sequences": [{"name": "fixture simple", "guid": "g1", "video_tracks": [
    {"index": 0, "muted": False, "locked": False, "clips": [{"name": "clip", "start": 0.0, "end": 6.0}]}],
    "audio_tracks": []}]}
AFTER = {"path": "a", "sequences": [{"name": "fixture simple", "guid": "g2", "video_tracks": [
    {"index": 0, "muted": False, "locked": False, "clips": [{"name": "clip", "start": 0.0, "end": 3.0},
                                                           {"name": "clip", "start": 3.0, "end": 6.0}]}],
    "audio_tracks": []}]}


def _pair(tmp_path, monkeypatch):
    """A kept pair: three save files whose reader output is BEFORE, AFTER and BEFORE again (undo)."""
    files = {w: tmp_path / f"{w}.prproj" for w in ("before", "after", "undo")}
    for w, f in files.items():
        f.write_bytes(w.encode())
    by_name = {"before.prproj": BEFORE, "after.prproj": AFTER, "undo.prproj": BEFORE}
    monkeypatch.setattr(snapshot.prproj_reader, "read_project", lambda p: json.loads(json.dumps(by_name[Path(p).name])))
    g = {"_file": "add-edit.json", "pair": {**{w: str(f) for w, f in files.items()},
                                            "sha256": {w: replay.sha(f) for w, f in files.items()}}}
    g["effect"] = snapshot.effect(files["before"], files["after"])
    g["undo_effect"] = []
    return g


def test_a_kept_pair_turns_back_into_its_golden(tmp_path, monkeypatch):
    g = _pair(tmp_path, monkeypatch)
    assert g["effect"] and all("guid" not in json.dumps(c) for c in g["effect"])  # save noise stripped
    assert replay.check_pair(g) == []


def test_a_planted_break_in_save_diff_fails_the_offline_replay(tmp_path, monkeypatch):
    g = _pair(tmp_path, monkeypatch)
    monkeypatch.setattr(snapshot.save_diff, "diff", lambda a, b: [])
    assert any("effect CHANGED" in p for p in replay.check_pair(g))


def test_a_changed_save_file_is_caught_by_its_hash(tmp_path, monkeypatch):
    g = _pair(tmp_path, monkeypatch)
    Path(g["pair"]["after"]).write_bytes(b"edited")
    assert any("after save changed" in p for p in replay.check_pair(g))


def test_no_pairs_is_not_a_pass(tmp_path, monkeypatch):
    monkeypatch.setattr(replay, "GOLDENS", tmp_path)
    r = replay.offline()
    assert r["pairs"] == 0 and r["pass"] is False


def test_the_fixture_guard_refuses_any_other_project(tmp_path):
    import pytest
    with pytest.raises(RuntimeError):
        snapshot.guard_fixture(r"G:\Me\works\20261124\real.prproj")
    snapshot.guard_fixture(str(snapshot.FIXTURE_DIR / "copy-20261129-1.prproj"))
    with pytest.raises(RuntimeError):
        snapshot.guard_fixture(str(snapshot.FIXTURE_DIR / "fixture.prproj"))


def test_feature_files_match_the_ledger():
    features = _load("features")
    want = features.render(json.loads(features.LEDGER.read_text(encoding="utf-8")))
    have = {f.name: f.read_text(encoding="utf-8") for f in features.FEATURES.glob("ledger-*.md")}
    assert want == have, "run python tools/premiere/features.py"
    for text in want.values():
        heads = [l for l in text.splitlines() if l.startswith("## ")]
        assert heads == ["## Sub-features", "## How to get to it (user POV)", "## Driving it with cdv.py", "## Gotchas"]


def test_project_items_compare_as_a_set(tmp_path, monkeypatch):
    # Round 29: Undo of Edit > Remove Unused re-adds the item last in list_project, with the save diff empty.
    monkeypatch.setattr(snapshot, "effect", lambda a, b: [])
    items = [{"name": "a.mp4"}, {"name": "b.mp4"}, {"name": "fixture simple"}]
    snap = lambda its: {"timeline": {}, "project": {"items": its}, "prproj": "x", "frames": {}, "menu": []}
    assert snapshot.is_empty(snapshot.diff(snap(items), snap([items[0], items[2], items[1]])))
    assert snapshot.diff(snap(items), snap([items[0], items[2]]))["project"]
