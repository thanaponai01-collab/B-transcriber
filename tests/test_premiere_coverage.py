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
