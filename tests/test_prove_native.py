import asyncio
import copy
import dataclasses
import json
import sys
import time
from datetime import datetime
from pathlib import Path

import pytest

from cutdeck import native_bridge, native_registry
from tools.premiere import prove_native as pn
from tools.premiere import snapshot

sys.path.insert(0, str(Path(__file__).parent / "fakes"))
from premiere_input import FakePremiere  # noqa: E402

REPO = Path(__file__).resolve().parents[1]
TABLE = {(r["context"], r["id"]): r["name"] for r in
         json.loads((REPO / "tests/fixtures/premiere-27.0-commands.json").read_text(encoding="utf-8"))["commands"]}
MENU = {s.id: s.menu_path for s in native_registry.SPECS if s.menu_path}
SECOND = 254016000000
ME = "cdv.py session-1"
OTHER_APP, PREMIERE = pn.Window(100, False), pn.Window(200, True)


class FakeLive:
    def __init__(self, tmp_path: Path, lag: int = 1):
        self.fake, self.lag, self.t, self.copies, self.pending = FakePremiere(), lag, 0.0, 0, []
        self.window, self.open, self.sent, self.calls, self.on_send = OTHER_APP, None, [], [], None
        self.active = str(snapshot.FIXTURE_DIR / "copy-20261203-000000.prproj")
        self.log = tmp_path / "premiere_commands.jsonl"
        self.log.write_text("", encoding="utf-8")

    def premiere(self, command, args):
        self.calls.append(json.dumps([command, args]))
        with self.fake.installed():
            return asyncio.run(self.fake.premiere(command, args))

    def send(self, session, context, id, name):
        return native_bridge.run_unregistered(session, context, id, name)

    def pipe(self, verb, timeout, args):
        self.sent.append(args["command"])
        self.pending.append([self.lag, MENU.get(args["command"], args["command"]), args["context"], args["command"]])
        if self.on_send:
            self.on_send(self)
        return {"status": "dispatched"}

    def read(self, kind, case):
        self.t += 0.1
        for p in self.pending:
            p[0] -= 1
            if p[0] == 0 and self.fake.bridge_acts(p[2], p[3]):
                self.fake.run(p[1])
        f = self.fake
        if kind == "timeline":
            return copy.deepcopy({"tracks": f.tracks, "markers": f.markers, "in": f.in_point, "out": f.out_point})
        if kind == "checkmark":
            return sorted(f.toggles) + [f.view.get("display_mode", "Composite Video")]
        if kind == "frame":
            return [c.get("disabled", False) for c in f.tracks["V1"]]
        if kind == "focus":
            return f.focus
        if kind == "selection":
            return sorted(f"{t}@{start}" for t, start in f.selected)
        raise AssertionError(kind)

    def table(self):
        return TABLE

    def projects(self):
        return self.open if self.open is not None else [Path(self.active).name]

    def active_project(self):
        return self.active

    def callers(self, window_s):
        return pn.callers_since(self.log, time.time() - window_s, lambda who: who == ME)

    def foreground(self):
        return self.window

    def fresh_copy(self):
        self.copies += 1
        self.window = PREMIERE
        clipboard = self.fake.clipboard  # Premiere's clipboard outlives the project
        self.fake, self.pending = FakePremiere(), []
        self.fake.clipboard = clipboard
        self.active = str(snapshot.FIXTURE_DIR / f"copy-20261203-00000{self.copies}.prproj")

    def front(self, window):
        self.window = window

    def clock(self):
        return self.t

    def logged(self, who: str, minutes_ago: float):
        at = datetime.fromtimestamp(time.time() - minutes_ago * 60).isoformat()
        with self.log.open("a", encoding="utf-8") as f:
            f.write(json.dumps({"time": at, "event": "start", "command": "read_timeline", "caller": who}) + "\n")


@pytest.fixture
def live(tmp_path, monkeypatch):
    fake = FakeLive(tmp_path)
    monkeypatch.setattr(native_bridge, "_send", fake.pipe)
    return fake


def prove(live, *ids, cases=None):
    return pn.prove(list(ids), live, run="20261203-000000-prove", premiere="27.0.0.88", today="2026-12-03",
                    evidence="prove-native-000000.json", cases=cases)


def with_setup(id: str, *setup: dict) -> dict:
    cases = pn.load_cases()
    return {**cases, id: dataclasses.replace(cases[id], setup=cases[id].setup + setup)}


@pytest.fixture
def files(tmp_path):
    proofs, facts = tmp_path / "native-proofs.json", tmp_path / "FACTS.md"
    proofs.write_bytes(native_registry.PROOFS.read_bytes())
    facts.write_text(f"# Facts\n\n{pn.FACTS_BEGIN}\nold\n{pn.FACTS_END}\n\nafter\n", encoding="utf-8")
    return proofs, facts


def test_a_kept_foreground_and_a_change_pass_and_write_a_proof_that_routes(live, files):
    live.lag = 3
    [out] = prove(live, "cmd.sequence.razorateditline")
    assert (out.verdict, out.readback, out.restore) == ("PASS", "timeline", "fresh copy")
    assert out.latency_s == pytest.approx(0.3)
    assert len(out.after["tracks"]["V1"]) == len(out.before["tracks"]["V1"]) + 1
    p = out.proof
    assert (p.effect, p.foreground, p.panel, p.table_hash, p.latency_s) == ("EFFECT_READ", "kept", "timeline", None, 0.3)
    assert native_registry.routes(p)

    proofs, facts = files
    others = {k: v for k, v in native_registry.load_proofs(proofs).items() if k != ("global", "cmd.sequence.razorateditline")}
    assert pn.write_proofs([out], proofs, facts) == 1
    written = native_registry.load_proofs(proofs)
    assert written[("global", "cmd.sequence.razorateditline")] == p
    assert {k: v for k, v in written.items() if k != ("global", "cmd.sequence.razorateditline")} == others
    assert "| `cmd.sequence.razorateditline` | global | EFFECT_READ | kept | timeline | 0.3 s |" in facts.read_text(encoding="utf-8")
    assert facts.read_text(encoding="utf-8").endswith(f"{pn.FACTS_END}\n\nafter\n")


def test_no_change_fails_and_its_proof_takes_the_id_off_the_bridge(live, files):
    cases = with_setup("cmd.sequence.razorateditline", {"command": "set_playhead", "args": {"sequence": "fixture simple", "ticks": str(10 * SECOND)}})
    [out] = prove(live, "cmd.sequence.razorateditline", cases=cases)
    assert (out.verdict, out.proof.effect, out.proof.foreground, out.latency_s, out.restore) == ("FAIL", "DID_NOTHING", "kept", None, None)
    assert out.after == out.before
    assert not native_registry.routes(out.proof)
    pn.write_proofs([out], *files)
    assert "cmd.sequence.razorateditline" not in native_registry.routed(native_registry.load_proofs(files[0]))


def test_premiere_taking_the_foreground_fails_even_when_the_command_worked(live):
    live.on_send = lambda f: setattr(f, "window", PREMIERE)
    [out] = prove(live, "cmd.sequence.razorateditline")
    assert (out.verdict, out.proof.effect, out.proof.foreground) == ("FAIL", "EFFECT_READ", "moved")
    assert not native_registry.routes(out.proof)


def test_the_user_moving_the_foreground_is_inconclusive_and_writes_nothing(live, files):
    live.on_send = lambda f: setattr(f, "window", pn.Window(300, False))
    [out] = prove(live, "cmd.sequence.razorateditline")
    assert (out.verdict, out.proof) == ("INCONCLUSIVE", None)
    before = files[0].read_bytes()
    assert pn.write_proofs([out], *files) == 0
    assert files[0].read_bytes() == before


def test_a_read_that_fails_after_the_send_is_inconclusive_and_the_next_id_gets_a_fresh_copy(live, monkeypatch):
    read = live.read
    def flaky(kind, case):
        if live.sent and not live.copies:
            raise ValueError("Premiere is busy")
        return read(kind, case)
    monkeypatch.setattr(live, "read", flaky)
    out, nxt = prove(live, "cmd.sequence.showthroughedits", "cmd.sequence.razorateditline")
    assert (out.verdict, out.proof, out.restore) == ("INCONCLUSIVE", None, "fresh copy")
    assert (nxt.verdict, live.copies) == ("PASS", 2)


@pytest.mark.parametrize("id, arrange, reason", [
    ("cmd.file.save", None, "denied, class save"),
    ("cmd.sequence.close.gaps.notreal", None, "unclassified"),
    ("cmd.edit.duplicate", None, "no proof case"),
    ("cmd.sequence.razorateditline", lambda f: setattr(f, "open", ["copy-20261203-000000.prproj", "user project.prproj"]), "only the run's fixture copy"),
    ("cmd.sequence.razorateditline", lambda f: setattr(f, "active", "E:/work/user project.prproj"), "not a fixture copy"),
    ("cmd.sequence.razorateditline", lambda f: f.logged("pp.py session-2", 10), "pp.py session-2"),
    ("cmd.sequence.razorateditline", lambda f: setattr(f, "window", PREMIERE), "Premiere is in front"),
])
def test_refused_ids_send_nothing_and_change_nothing(live, id, arrange, reason):
    if arrange:
        arrange(live)
    start = copy.deepcopy(live.fake.state())
    [out] = prove(live, id)
    assert out.verdict == "REFUSED" and reason in out.reason, out.reason
    assert out.proof is None and live.sent == [] and live.fake.state() == start


def test_a_caller_older_than_30_min_or_the_run_itself_does_not_refuse(live):
    live.logged("pp.py session-2", 40)
    live.logged(ME, 1)
    assert [o.verdict for o in prove(live, "cmd.sequence.razorateditline")] == ["PASS"]


@pytest.mark.parametrize("id", ["cmd.sequence.showthroughedits", "cmd.clip.enable"])
def test_an_inverse_that_reads_back_the_start_restores_without_a_fresh_copy(live, id):
    [out] = prove(live, id)
    assert (out.verdict, out.restore, live.copies) == ("PASS", "inverse", 0)
    assert live.read(out.readback, None) == out.before != out.after


@pytest.mark.parametrize("id, change", [
    ("cmd.sequence.razorateditline", {"inverse": ({"command": "set_playhead", "args": {"sequence": "fixture simple", "ticks": "0"}},)}),
    ("cmd.sequence.showthroughedits", {"setup": None}),
])
def test_an_inverse_that_leaves_the_copy_changed_still_gets_a_fresh_copy(live, id, change):
    cases = pn.load_cases()
    mark_in = {"command": "menu_command", "args": {"path": "Markers > Mark In", "sequence": "fixture simple", "focus": None}, "undo": True}
    change = {**change, "setup": cases[id].setup + (mark_in,)} if "setup" in change else change
    [out] = prove(live, id, cases={**cases, id: dataclasses.replace(cases[id], **change)})
    assert (out.verdict, out.restore, live.copies) == ("PASS", "fresh copy", 1)


def test_an_edit_the_harness_cannot_take_back_gets_a_fresh_copy_before_the_next_id(live):
    lift, nxt = prove(live, "cmd.sequence.lift", "cmd.sequence.razorateditline")
    assert (lift.verdict, lift.restore, nxt.verdict, nxt.restore, live.copies) == ("PASS", "fresh copy", "PASS", "fresh copy", 2)
    assert lift.proof.wall_s > lift.latency_s and lift.proof.evidence == "prove-native-000000.json cmd.sequence.lift"


def test_a_rerun_on_the_same_copy_proves_again(live):
    assert [o.verdict for o in prove(live, "cmd.sequence.razorateditline")] == ["PASS"]
    assert [o.verdict for o in prove(live, "cmd.sequence.razorateditline")] == ["PASS"]
    assert live.window == OTHER_APP


@pytest.mark.parametrize("panel", ["program", "effect_controls"])
def test_a_panel_focus_id_proves_on_the_focus_read_and_its_proof_routes_that_focus(live, panel):
    spec = native_registry.FOCUS_SPECS[panel]
    [out] = prove(live, spec.id)
    assert (out.verdict, out.readback, out.before, out.after) == ("PASS", "focus", "timeline", spec.id)
    assert (out.restore, live.copies, live.fake.focus) == ("inverse", 0, "timeline")
    assert native_registry._route(spec, {(spec.context, spec.id): out.proof}) is not None


NUDGES = {"up": "down", "down": "up", "up3": "down3", "down3": "up3"}


@pytest.mark.parametrize("nudge", NUDGES)
def test_a_volume_nudge_proves_on_the_clip_level_and_its_opposite_nudge_restores_it(live, nudge):
    id = f"cmd.clip.audiooptions.nudgevolume{nudge}"
    live.fake.tracks["A1"][0]["volume"] = 0
    [out] = prove(live, id)
    assert (out.verdict, out.readback, out.restore, live.copies) == ("PASS", "timeline", "inverse", 0)
    assert live.sent == [id, f"cmd.clip.audiooptions.nudgevolume{NUDGES[nudge]}"]
    assert out.before != out.after and live.read("timeline", None) == out.before
    assert native_registry.routes(out.proof) and out.proof.panel == "timeline"


COMPOSITE = "cmd.monitor.output.composite"


def test_a_program_monitor_id_that_needs_program_focus_does_nothing_on_the_timeline_panel(live):
    [out] = prove(live, COMPOSITE)
    assert (out.verdict, out.proof.effect, out.proof.panel, out.restore) == ("FAIL", "DID_NOTHING", "timeline", None)
    assert not native_registry.routes(out.proof)


def test_a_case_on_the_program_panel_focuses_it_inside_the_bracket_and_its_proof_routes_that_panel(live):
    cases = pn.load_cases()
    cases = {**cases, COMPOSITE: dataclasses.replace(cases[COMPOSITE], panel="program")}
    [out] = prove(live, COMPOSITE, cases=cases)
    assert (out.verdict, out.proof.panel, out.proof.context) == ("PASS", "program", "program.monitor")
    assert live.sent == ["uif.window.Program Monitors", COMPOSITE]
    assert (out.before[-1], out.after[-1]) == ("Red", "Composite Video")
    assert native_registry.routes(out.proof) and live.window == OTHER_APP


def test_a_case_on_a_panel_the_harness_cannot_focus_is_refused_on_load(tmp_path):
    rows = json.loads(pn.CASES.read_text(encoding="utf-8"))["cases"]
    (tmp_path / "c.json").write_text(json.dumps({"cases": [{**rows[0], "panel": "source"}]}), encoding="utf-8")
    with pytest.raises(ValueError, match="panel 'source'"):
        pn.load_cases(tmp_path / "c.json")


def test_an_id_read_from_a_crlf_file_proves_as_the_bare_id(live):
    [out] = prove(live, "cmd.sequence.razorateditline\r")
    assert (out.id, out.verdict, out.proof.id) == ("cmd.sequence.razorateditline", "PASS", "cmd.sequence.razorateditline")


COPIED = ("V1@0", "A1@0")


def test_copy_passes_when_the_follow_up_paste_shows_the_copied_clips(live):
    [out] = prove(live, "cmd.edit.copy")
    assert (out.verdict, out.readback, out.restore) == ("PASS", "timeline", "fresh copy")
    assert (out.proof.effect, out.proof.foreground) == ("EFFECT_READ", "kept")
    assert live.sent == ["cmd.edit.copy"]
    assert {t: len(cs) for t, cs in out.after["tracks"].items() if cs} == {"V1": 2, "A1": 2}


@pytest.mark.parametrize("clipboard", ["primed", "empty", "stale"])
def test_a_copy_that_did_nothing_fails_whatever_the_clipboard_held(live, clipboard):
    cases = pn.load_cases()
    if clipboard != "primed":  # no prime: the paste pastes what an earlier run left, or nothing
        select = {"command": "select_clips", "args": {"sequence": "fixture simple", "clips": list(COPIED)}}
        cases["cmd.edit.copy"] = dataclasses.replace(cases["cmd.edit.copy"], setup=cases["cmd.edit.copy"].setup[:1] + (select,))
    if clipboard == "stale":  # an earlier copy of the very clips this one copies
        live.fake.selected = {(c.split("@")[0], 0) for c in COPIED}
        live.fake.run("Edit > Copy")
    live.on_send = lambda f: f.pending.pop()  # the Bridge answered dispatched and nothing ran
    [out] = prove(live, "cmd.edit.copy", cases=cases)
    assert (out.verdict, out.proof.effect, out.proof.foreground) == ("FAIL", "DID_NOTHING", "kept"), out.reason


def test_the_save_read_back_sees_frame_blending_and_not_its_undo():
    pair = REPO / "docs/research/premiere-goldens/pairs/clip-frame-blending"
    before, after, undo = (pn.saved_state(pair / f"{n}.prproj") for n in ("before", "after", "undo"))
    assert pn._changed("save", before, after) and not pn._changed("save", before, undo)


def test_no_undo_or_history_command_is_ever_sent(live):
    prove(live, "cmd.sequence.lift", "cmd.sequence.showthroughedits", "cmd.clip.enable", "cmd.sequence.razorateditline")
    assert live.sent and not [s for s in live.sent if "undo" in s or "history" in s]
    assert live.calls and not [c for c in live.calls if "Undo" in c or "history" in c]


def test_every_case_runs_a_spec_or_a_probe_allowed_id_on_one_command_table_row():
    cases = pn.load_cases()
    specs = {s.id: s.context for s in native_registry.SPECS}
    assert set(specs) <= set(cases)
    for case in cases.values():
        assert case.setup[0] == {"command": "open_sequence", "args": {"sequence": case.sequence}}
        assert case.context == specs.get(case.id, case.context)
        for context, id in [(case.context, case.id)] + [(s["context"], s["native"]) for s in case.inverse if "native" in s]:
            assert (context, id) in TABLE and pn.deny.native(id, TABLE[(context, id)]) is None, id


def test_the_facts_table_is_the_proofs_file():
    text = pn.FACTS.read_text(encoding="utf-8")
    assert f"{pn.FACTS_BEGIN}\n{pn.facts_table(native_registry.load_proofs())}\n{pn.FACTS_END}" in text


def test_the_selection_read_back_names_the_selected_clips_of_every_track():
    timeline = {"tracks": [{"id": "V1", "clips": [{"id": "V1@0", "selected": True}, {"id": "V1@762048000000", "selected": False}]},
                           {"id": "V2", "clips": []},
                           {"id": "A1", "clips": [{"id": "A1@0", "selected": True}]}]}
    live = pn.LivePremiere(lambda command, args: timeline, None, None, None)
    assert live.read("selection", pn.load_cases()["cmd.tlnav.select.clip.at.playhead"]) == ["A1@0", "V1@0"]


def test_select_clip_at_playhead_passes_on_the_selection_and_its_inverse_clears_it(live):
    [out] = prove(live, "cmd.tlnav.select.clip.at.playhead")
    assert (out.verdict, out.before, out.after) == ("PASS", [], ["A1@0", "V1@0"]), out.reason
    assert (out.restore, live.copies, out.proof.readback) == ("inverse", 0, "selection")
