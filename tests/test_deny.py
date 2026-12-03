"""cutdeck/deny.json: one deny file for every route, and the Bridge's allow side (issue 324 B2, gate 2).

The must-deny set is computed here from frozen rules, never from deny.json: the plan's regex
(docs/plans/bridge-epic-324/evidence/guardrail_baselines.py) and the ledger's AI and user rules as
they stood on trunk. So the gate cannot pass by agreeing with the file it checks."""
import importlib.util
import json
import re
import sys
from pathlib import Path

import pytest

from cutdeck import deny, keys, menu, native_bridge, native_registry
from cutdeck.native_bridge import NativeBridgeError

REPO = Path(__file__).resolve().parents[1]
ROWS = json.loads((REPO / "tests" / "fixtures" / "premiere-27.0-commands.json").read_text(encoding="utf-8"))["commands"]

# Trunk rules, frozen as they were before B2 (cutdeck/menu.py, cutdeck/keys.py, tools/premiere/ledger.py).
# The menu also refused every item ending "..." (menu.runnable, menu.find).
TRUNK_MENU = re.compile(r"^file > (exit|close|open|new|export|save as|save a copy|revert|import)|^help >|\.\.\.$", re.I)
TRUNK_KEYS = re.compile(r"exit|quit|close|export|saveas|save\.as|file\.new|file\.open|revert|render\.(all|inout)|cmd\.file\.save$", re.I)
TRUNK_AI = re.compile(r"assistant|agents|mcp|genai|generative|genextend|genvariations|enhancespeech|"
                      r"enhanceaudio|translat|credit|firefly|hslscript", re.I)
TRUNK_USER_NAME = re.compile(r"\.export|export\.|exportcube|exportlook|\.exit$|\.quit|file\.close|closeall|"
                             r"openproject|file\.open|openproduction|saveas|savecopy|saveastemplate|revert|"
                             r"file\.import|importfrom", re.I)
PLAN_MUST_DENY = re.compile(r"(^cmd\.file\.save|saveallprojects|wingtip\.saveproject|closeproject|^cmd\.history\.|^cmd\.edit\.(undo|redo)$|^cmd\.sequence\.preview|renderandreplace|^cmd\.track\.(bidirectional|forward|backward)|generatecaptions|transcribeasset|24genextend|25rangeselection|18smartselection|mask\.or\.selection|autotone|^cmd\.edit\.preferences\.|managepresets|settingsviewer|removeunused|consolidateduplicates|workspace\.delete|deletevideopreviews|deleteworkareavideopreviews|aeify)")
V01_WORDS = ["exit", "quit", "close", "open", "new", "import", "export", "save as", "saveas", "save a copy", "saveacopy", "revert", "help"]


def never_run_v01(id: str, name: str) -> bool:
    """Port of tools/native-cutdeck/CutDeckBridge.cpp neverRun (plugin v0.1)."""
    has = lambda t, w: re.search(r"(?<![a-z0-9])" + re.escape(w) + r"(?![a-z0-9])", t) is not None
    i, n = id.lower(), name.lower()
    return n.endswith("...") or n.endswith("\u2026") or any(has(i, w) or has(n, w) for w in V01_WORDS)


MUST = [r for r in ROWS if PLAN_MUST_DENY.search(r["id"]) or TRUNK_AI.search(r["id"]) or TRUNK_USER_NAME.search(r["id"])]


def _ledger():
    spec = importlib.util.spec_from_file_location("ledger_for_deny", REPO / "tools" / "premiere" / "ledger.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules["ledger_for_deny"] = module
    spec.loader.exec_module(module)
    return module


ledger = _ledger()
CATALOGUE = ledger.merge_menu_rows(ledger.fold_dynamic(
    json.loads((REPO / "docs" / "research" / "premiere-catalogue.json").read_text(encoding="utf-8"))["commands"]))[0]
MENU_PATHS = sorted({e["path"] for r in CATALOGUE.values() for e in r["menu_bar"]})
KEY_IDS = sorted(set(CATALOGUE) | {r["id"] for r in ROWS})

# Where deny.json refuses more than trunk did, on purpose: the class and why.
WIDENINGS = {
    "menu": {
        "ai": "the user's rule: never spend Adobe credits or run AI features, by any route (CLAUDE.md rule 2)",
        "user-rules": "the ledger already marked these REFUSED-by-rule (preferences, workspaces, project switch, "
                      "Team Projects, other Adobe apps); trunk's menu route still ran them",
        "destructive-cleanup": "deletes project items, render files or workspaces with no read-back",
    },
    "keys": {
        "save": "a save writes the user's .prproj; agents save with save_project, or File > Save on the menu",
        "ai": "the user's rule: never spend Adobe credits or run AI features, by any route (CLAUDE.md rule 2)",
        "user-rules": "the ledger's user rules (import, open production, save a copy) now hold on every route",
        "project-lifecycle": "closing or opening a project from a panel or production folder",
        "recording": "recording arms hardware and writes media",
        "mask-edits": "these open a dialog or delete a mask",
        "destructive-cleanup": "deletes project items, render files or workspaces with no read-back",
        "dialog": "preferences and preset managers open a dialog",
    },
}


def verdict(row) -> str:
    c = deny.native(row["id"], row["name"])
    return c.name if c else "probe-allowed"


def test_the_must_deny_set_and_the_v01_baseline():
    # guardrail_baselines.py on trunk: 108 must-deny ids, 45 of them pass the v0.1 plugin rule.
    assert len(ROWS) == 1486 and len({(r["context"], r["id"]) for r in ROWS}) == 1486
    assert len(MUST) == 108
    assert sum(not never_run_v01(r["id"], r["name"]) for r in MUST) == 45


def test_every_fixture_row_is_classed_exactly_once():
    verdicts = {(r["context"], r["id"]): verdict(r) for r in ROWS}
    assert len(verdicts) == 1486
    names = {c.name for c in deny.CLASSES if "native" in c.routes}
    assert set(verdicts.values()) <= names | {"probe-allowed"}
    assert names <= set(verdicts.values()), "a native class that matches no row of the 27.0 table"


def test_gate_2_every_must_deny_id_is_denied_on_the_bridge():
    leaks = [f"{r['context']} {r['id']}" for r in MUST if deny.native(r["id"], r["name"]) is None]
    assert leaks == [], f"gate 2: {len(leaks)} of {len(MUST)} must-deny ids are not denied: {leaks}"


def test_every_row_the_v01_plugin_refused_stays_denied():
    loosened = [f"{r['context']} {r['id']}" for r in ROWS if never_run_v01(r["id"], r["name"]) and deny.native(r["id"], r["name"]) is None]
    assert loosened == []


def test_every_must_deny_id_is_refused_on_every_route_its_class_names():
    missed = []
    for r in MUST:
        c = deny.native(r["id"], r["name"])
        if c is None:
            missed.append(f"{r['id']}: no class")
            continue
        if "keys" in c.routes and keys.blocked(r["id"]) is None:
            missed.append(f"{r['id']}: keys")
        for e in (CATALOGUE.get(r["id"]) or {}).get("menu_bar", []):
            if "menu" in c.routes and menu.blocked(e["path"]) is None:
                missed.append(f"{r['id']}: menu {e['path']}")
    assert missed == []


def test_each_class_refuses_its_ids_menu_items_too():
    """A class that names the menu covers every main-menu item of each command id it matches."""
    missed = [f"{c.name}: {name} {e['path']}" for name, r in CATALOGUE.items() for c in deny.CLASSES
              if "menu" in c.routes and c.matches_id(name) for e in r["menu_bar"] if menu.blocked(e["path"]) is None]
    assert missed == []


def test_each_class_refuses_the_ids_of_its_menu_items_too():
    """A class that refuses a menu item by its path refuses that item's command id on its other routes."""
    missed = [f"{c.name}: {name} ({e['path']}) on {route}" for name, r in CATALOGUE.items() if not name.startswith("menu:")
              for c in deny.CLASSES if c.menu_prefixes for e in r["menu_bar"] if e["path"].lower().startswith(c.menu_prefixes)
              for route, refused in (("native", deny.native(name)), ("keys", deny.keys(name)))
              if route in c.routes and refused is None]
    assert missed == []


def test_no_registry_id_is_denied_on_any_route():
    names = {(r["context"], r["id"]): r["name"] for r in ROWS}
    for s in native_registry.SPECS:
        assert (s.context, s.id) in names, s.id
        assert deny.native(s.id, names[(s.context, s.id)]) is None, s.id
        assert keys.blocked(s.id) is None, s.id
        assert s.menu_path is None or menu.blocked(s.menu_path) is None, s.menu_path


def test_history_and_undo_are_denied_on_the_bridge_only():
    assert {deny.native(i).name for i in ("cmd.edit.undo", "cmd.edit.redo", "cmd.history.clearhistory")} == {"history"}
    assert menu.blocked("Edit > Undo") is None and menu.blocked("Edit > Redo") is None
    assert keys.blocked("cmd.edit.undo") is None
    assert menu.blocked("File > Save") is None  # helper.PANEL_FREE: the way to save with no panel


def test_menu_edit_undo_still_runs(monkeypatch):
    monkeypatch.setattr(menu, "items", lambda window=None: [{"path": "Edit > Undo", "keys": "Ctrl+Z", "id": 57643, "enabled_hint": True}])
    assert menu.find("Edit > Undo")["id"] == 57643


@pytest.mark.parametrize("route, universe, trunk, blocked", [
    ("menu", MENU_PATHS, TRUNK_MENU, lambda p: menu.blocked(p)),
    ("keys", KEY_IDS, TRUNK_KEYS, lambda i: keys.blocked(i)),
])
def test_menu_and_keys_refuse_what_trunk_did_plus_listed_widenings(route, universe, trunk, blocked):
    narrowed = [x for x in universe if trunk.search(x) and blocked(x) is None]
    assert narrowed == [], f"{route}: no longer refused: {narrowed}"
    widened = {x: blocked(x).name for x in universe if not trunk.search(x) and blocked(x) is not None}
    unlisted = {x: c for x, c in widened.items() if c not in WIDENINGS[route]}
    assert unlisted == {}, f"{route}: refused now by a class not listed in WIDENINGS: {unlisted}"
    assert set(widened.values()) == set(WIDENINGS[route]), "a listed widening that refuses nothing new"


@pytest.fixture
def pipe(monkeypatch):
    """The Bridge's transport, faked: records what would have reached the pipe."""
    sent = []
    monkeypatch.setattr(native_bridge, "_send", lambda verb, timeout, args: sent.append((verb, args)) or {"status": "dispatched"})
    return sent


@pytest.mark.parametrize("row", MUST, ids=lambda r: f"{r['context']}:{r['id']}")
def test_the_bridge_refuses_each_must_deny_id_with_its_class_and_sends_nothing(pipe, row):
    with pytest.raises(NativeBridgeError) as raised:
        native_bridge.call("cmd.run", context=row["context"], command=row["id"])
    assert raised.value.code == "denied" and raised.value.deny_class == deny.native(row["id"], row["name"]).name
    session = native_registry.ProofSession(project="C:/scratch/copy-20261203-000000.prproj", run="test")
    with pytest.raises(NativeBridgeError, match="denied"):
        native_bridge.run_unregistered(session, row["context"], row["id"], row["name"])
    assert pipe == []


def test_an_id_outside_the_registry_is_refused_as_unregistered(pipe):
    with pytest.raises(NativeBridgeError) as raised:
        native_bridge.call("cmd.run", context="global", command="cmd.sequence.close.gaps.notreal")
    assert (raised.value.code, raised.value.deny_class) == ("denied", "unregistered")
    with pytest.raises(NativeBridgeError, match="unregistered"):  # a registry id in another context
        native_bridge.call("cmd.run", context="timeline", command="cmd.sequence.lift")
    assert pipe == []


def test_a_registry_id_reaches_the_pipe(pipe):
    native_bridge.call("cmd.run", context="global", command="cmd.sequence.lift")
    assert pipe == [("cmd.run", {"context": "global", "command": "cmd.sequence.lift"})]


def test_a_proof_session_runs_a_probe_allowed_id_and_nothing_else(pipe):
    row = next(r for r in ROWS if r["id"] == "cmd.timeline.nudge.right.one")
    assert verdict(row) == "probe-allowed"
    with pytest.raises(NativeBridgeError, match="unregistered"):
        native_bridge.call("cmd.run", context=row["context"], command=row["id"])
    session = native_registry.ProofSession(project="C:/scratch/copy-20261203-000000.prproj", run="test")
    native_bridge.run_unregistered(session, row["context"], row["id"], row["name"])
    with pytest.raises(NativeBridgeError, match="ProofSession"):
        native_bridge.run_unregistered(object(), row["context"], row["id"], row["name"])
    assert pipe == [("cmd.run", {"context": row["context"], "command": row["id"]})]


def test_a_bad_deny_file_is_refused_on_load(tmp_path):
    rows = json.loads(deny.PATH.read_text(encoding="utf-8"))["classes"]
    for bad, message in (({**rows[0], "regex": "x"}, "keys must be"), ({**rows[0], "routes": ["uxp"]}, "routes must be"),
                         ({**rows[0], "ids": [1]}, "list of strings")):
        (tmp_path / "d.json").write_text(json.dumps({"classes": [bad]}), encoding="utf-8")
        with pytest.raises(ValueError, match=message):
            deny.load(tmp_path / "d.json")
