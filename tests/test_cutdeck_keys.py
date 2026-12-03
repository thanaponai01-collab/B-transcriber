"""Keyboard route (cutdeck/keys.py): .kys parsing, which binding is pressed, and the focus guard."""
import asyncio
import dataclasses
import sys
from pathlib import Path

import pytest

from cutdeck import keys, menu, native_registry
from cutdeck.native_bridge import NativeBridgeError
from tools.premiere import focus_scenario

sys.path.insert(0, str(Path(__file__).parent / "fakes"))
from premiere_input import FOREGROUND_START, PREMIERE_HWND, FakePremiere  # noqa: E402

KYS = """<?xml version="1.0" encoding="UTF-8"?>
<PremiereData Version="3"><shortcuts Version="6"><platform>windows</platform>
<mode.Edit Version="1">
 <context.global Version="1"><itemcount>6</itemcount>
  <item.0 Version="1"><commandname>cmd.sequence.razorateditline.all</commandname>
   <modifier.shift>false</modifier.shift><modifier.alt>true</modifier.alt><modifier.ctrl>true</modifier.ctrl>
   <virtualkey>2147483738</virtualkey></item.0>
  <item.1 Version="1"><commandname>cmd.sequence.razorateditline.all</commandname>
   <modifier.shift>true</modifier.shift><modifier.alt>false</modifier.alt><modifier.ctrl>true</modifier.ctrl>
   <virtualkey>2147483723</virtualkey></item.1>
  <item.2 Version="1"><commandname>cmd.edit.rippledelete</commandname>
   <modifier.shift>true</modifier.shift><modifier.alt>false</modifier.alt><modifier.ctrl>false</modifier.ctrl>
   <virtualkey>35</virtualkey></item.2>
  <item.3 Version="1"><commandname>cmd.file.exit</commandname>
   <modifier.shift>false</modifier.shift><modifier.alt>false</modifier.alt><modifier.ctrl>true</modifier.ctrl>
   <virtualkey>2147483729</virtualkey></item.3>
  <item.4 Version="1"><commandname>cmd.odd.key</commandname>
   <modifier.shift>false</modifier.shift><modifier.alt>false</modifier.alt><modifier.ctrl>false</modifier.ctrl>
   <virtualkey>3221225522</virtualkey></item.4>
  <item.5 Version="1"><commandname>cmd.unbound</commandname></item.5>
 </context.global>
</mode.Edit>
<mode.Color Version="1"><context.global Version="1"><itemcount>0</itemcount></context.global></mode.Color>
</shortcuts></PremiereData>"""


@pytest.fixture()
def table(tmp_path, monkeypatch):
    path = tmp_path / "user.kys"
    path.write_text(KYS, encoding="utf-8")
    monkeypatch.setattr(keys, "active_kys", lambda: path)
    return keys.load(path)


def test_parses_bindings_and_key_names(table):
    assert [s.keys() for s in table["cmd.sequence.razorateditline.all"]] == ["Ctrl+Alt+Z", "Ctrl+Shift+K"]
    assert table["cmd.edit.rippledelete"][0].keys() == "Shift+Delete"
    assert "cmd.unbound" not in table


def test_a_ctrl_alt_binding_is_picked_last(table):
    # Live 2026-11-21: the user's Ctrl+Alt+Z did nothing, Ctrl+Shift+K cut.
    assert keys.pick(table, "cmd.sequence.razorateditline.all").keys() == "Ctrl+Shift+K"


def test_blocked_unbound_and_unknown_keys_are_refused(table):
    for command, why in (("cmd.file.exit", "never pressed"), ("cmd.nothing", "no shortcut"), ("cmd.odd.key", "cannot press")):
        with pytest.raises(ValueError, match=why):
            keys.pick(table, command)
    listed = {c["command"]: c["pressable"] for c in keys.list_commands()}
    assert listed["cmd.file.exit"] is False and listed["cmd.odd.key"] is False and listed["cmd.edit.rippledelete"] is True


class FakeBackend:
    def __init__(self, actives):
        self.actives, self.calls = list(actives), []

    async def premiere(self, command, args=None):
        self.calls.append((command, args))
        if command == "read_sequence":
            return {"name": self.actives.pop(0)}
        return {}


def test_presses_only_when_the_timeline_kept_the_sequence(table, monkeypatch):
    pressed, posted = [], []
    monkeypatch.setattr(keys, "focus_panel", lambda panel: pytest.fail("timeline focus goes through open_sequence"))
    monkeypatch.setattr(menu, "invoke", lambda path, front=False: posted.append(path) or {})
    monkeypatch.setattr(keys, "_bring_to_front", lambda hwnd: True)
    monkeypatch.setattr(keys.screenshot, "premiere_window", lambda: 1)
    monkeypatch.setattr(keys, "press_command", lambda command: pressed.append(command) or {"command": command})
    ok = FakeBackend(["Edit", "Edit"])
    out = asyncio.run(keys.run_command(ok.premiere, "cmd.edit.rippledelete", "timeline", "Edit"))
    assert pressed == ["cmd.edit.rippledelete"] and out["sequence"] == "Edit"
    assert ok.calls[0] == ("open_sequence", {"sequence": "Edit"})
    assert posted == []  # open_sequence focuses the named timeline: no menu post, never a cycling key

    moved = FakeBackend(["Edit", "ALL"])
    with pytest.raises(RuntimeError, match="switched to 'ALL'"):
        asyncio.run(keys.run_command(moved.premiere, "cmd.edit.rippledelete", "timeline"))
    assert pressed == ["cmd.edit.rippledelete"]  # nothing more pressed
    assert moved.calls[-1] == ("open_sequence", {"sequence": "Edit"})  # the right sequence is reopened


def test_menu_labels_and_what_is_never_run():
    assert menu._clean("&Add Edit to All Tracks	Ctrl+Alt+Z") == ("Add Edit to All Tracks", "Ctrl+Alt+Z")
    assert menu._clean("Save && Close") == ("Save & Close", "")
    item = lambda path: {"path": path}
    assert menu.runnable(item("Edit > Undo")) and menu.runnable(item("Sequence > Add Edit to All Tracks"))
    for path in ("File > Exit", "File > Close Project", "File > Export > Media...", "File > Save As...",
                 "Clip > Speed/Duration...", "Help > Premiere Pro Help..."):
        assert not menu.runnable(item(path)), path


def test_menu_find_refuses_blocked_dialog_and_unknown(monkeypatch):
    fake = [{"path": "Edit > Undo", "keys": "Ctrl+Z", "id": 57643, "enabled_hint": True},
            {"path": "File > Exit", "keys": None, "id": 1, "enabled_hint": True},
            {"path": "Clip > Nest...", "keys": None, "id": 2, "enabled_hint": True}]
    monkeypatch.setattr(menu, "items", lambda window=None: fake)
    assert menu.find("edit >undo")["id"] == 57643
    for path, why in (("File > Exit", "never run"), ("Clip > Nest...", "dialog"), ("Edit > Nope", "No menu item")):
        with pytest.raises(ValueError, match=why):
            menu.find(path)


def test_a_bare_letter_is_sent_without_shift(monkeypatch):
    # The .kys stores letters uppercase (W = 0x80000057); typing 'W' needs Shift, so W went out as
    # Shift+W (Extend Next Edit) and rolled the edit (PREMIERE_FACTS "Keys sent letters with Shift").
    sent = []
    monkeypatch.setattr(keys, "_send", sent.append)
    keys.press(keys.Shortcut("cmd.sequence.rippletrimnextedittoplayhead", "global", False, False, False, 0x80000057))
    keys.press(keys.Shortcut("cmd.sequence.extendnextedittoplayhead", "global", False, True, False, 0x80000057))
    keys.press(keys.Shortcut("cmd.sequence.razorateditline", "global", True, False, False, 0x8000004B))
    assert sent == [[0x57], [0x10, 0x57], [0x11, 0x4B]]


def test_punctuation_keys_ignore_the_active_keyboard_layout(monkeypatch):
    # On the Thai layout "." is Shift+' and "," is a Thai letter's key: the overwrite and insert
    # keys did nothing in Premiere until keys were mapped with US English (live 2026-11-30).
    sent = []
    monkeypatch.setattr(keys, "_send", sent.append)
    keys.press(keys.Shortcut("cmd.clip.overlay", "global", False, False, False, 0x8000002E))
    keys.press(keys.Shortcut("cmd.clip.insert", "global", False, False, False, 0x8000002C))
    assert sent == [[0xBE], [0xBC]]


def test_the_users_kys_is_found_under_onedrive_newest_version_first(tmp_path, monkeypatch):
    # This PC keeps Documents under OneDrive; only ~\Documents was searched, so Defaults.kys was read.
    one, docs = tmp_path / "OneDrive", tmp_path / "Documents"
    for root, version in ((one, "27.0"), (one, "9.0"), (docs, "26.0")):
        folder = root / version / "Profile-u" / "Win"
        folder.mkdir(parents=True)
        (folder / "mine.kys").write_text(KYS, encoding="utf-8")
    monkeypatch.setattr(keys, "PROFILE_ROOTS", [one, docs])
    assert keys.active_kys() == one / "27.0" / "Profile-u" / "Win" / "mine.kys"


def test_menu_items_reads_each_check_mark(monkeypatch):
    """View > Playback Resolution shows its value as a check mark (MF_CHECKED, round 26): items() reads it."""
    menus = {"bar": [("&View", "view")], "view": [("Playback Resolution", "res")],
             "res": [("Full", 0), ("1/&2", 0x8), ("1/4\tCtrl+4", 0x1)]}  # 0x8 checked, 0x1 grayed

    class User32:
        def SendMessageW(self, *a): return 0
        def GetMenu(self, hwnd): return "bar"
        def GetMenuItemCount(self, m): return len(menus[m])
        def GetMenuStringW(self, m, i, buf, n, flags): buf.value = menus[m][i][0]
        def GetSubMenu(self, m, i): return menus[m][i][1] if isinstance(menus[m][i][1], str) else 0
        def GetMenuItemID(self, m, i): return 100 + i
        def GetMenuState(self, m, i, flags): return menus[m][i][1]

    monkeypatch.setattr(menu, "_user32", User32)
    got = {it["path"]: (it["checked"], it["enabled_hint"], it["keys"]) for it in menu.items(window=1)}
    assert got == {"View > Playback Resolution > Full": (False, True, None),
                   "View > Playback Resolution > 1/2": (True, True, None),
                   "View > Playback Resolution > 1/4": (False, False, "Ctrl+4")}


SEQ = "fixture simple"
ADD_EDIT_ALL = "cmd.sequence.razorateditline.all"


@pytest.fixture
def proved_focus(monkeypatch):
    template = native_registry.ROUTED["cmd.sequence.lift"].proof
    monkeypatch.setattr(native_registry, "FOCUS_ROUTED", {
        panel: native_registry.Route(spec, dataclasses.replace(template, id=spec.id, context=spec.context, readback="focus"))
        for panel, spec in native_registry.FOCUS_SPECS.items()})


def helper(fake, command, args):
    with fake.installed(bridge=True):
        return asyncio.run(fake.premiere(command, args))


@pytest.mark.parametrize("command, args, fronts", [
    ("menu_command", {"path": "Sequence > Add Edit to All Tracks", "sequence": SEQ}, 0),
    ("key_command", {"command": ADD_EDIT_ALL, "sequence": SEQ}, 0),
    ("native_command", {"command": ADD_EDIT_ALL, "sequence": SEQ}, 0),
    ("native_command", {"command": ADD_EDIT_ALL, "focus": None}, 0),
    pytest.param("key_command", {"command": "cmd.timeline.slide.left.one", "sequence": SEQ}, 1, id="no-proof-key-route"),
    pytest.param("menu_command", {"path": "Edit > Undo", "sequence": SEQ}, 1, id="never-bridge-menu-route"),
])
def test_the_bridge_route_takes_no_foreground_and_the_key_route_takes_it_once(command, args, fronts):
    fake = FakePremiere()
    fake.playhead = 2 * 254016000000
    out = helper(fake, command, args)
    assert fake.fronts == fronts and (fake.foreground == FOREGROUND_START) == (fronts == 0)
    assert (out.get("route") == "native" or command == "native_command") == (fronts == 0)
    assert "uif.window.Timelines" not in fake.focus_ids


@pytest.mark.parametrize("focus", ["program", "effect_controls", "source", "project"])
def test_without_a_focus_proof_native_command_refuses_a_panel_focus_and_sends_nothing(focus, monkeypatch):
    monkeypatch.setattr(native_registry, "FOCUS_ROUTED", {})
    fake = FakePremiere()
    with pytest.raises(NativeBridgeError, match=f"denied: unregistered: focus {focus} has no Bridge focus id"):
        helper(fake, "native_command", {"command": ADD_EDIT_ALL, "focus": focus})
    assert fake.fronts == 0 and fake.focus_ids == [] and fake.bridge_sent == []


COMPOSITE = "View > Display Mode > Composite Video"


@pytest.fixture
def composite_on_program(monkeypatch):
    template = native_registry.ROUTED["cmd.monitor.output.red"].proof
    spec = next(s for s in native_registry.SPECS if s.id == "cmd.monitor.output.composite")
    route = native_registry.Route(spec, dataclasses.replace(template, id=spec.id, context=spec.context, panel="program"))
    monkeypatch.setitem(native_registry.ROUTED, spec.id, route)


@pytest.mark.parametrize("focus", [None, "program"])
def test_a_program_panel_route_focuses_the_program_monitor_by_the_bridge_before_its_id(proved_focus, composite_on_program, focus):
    fake = FakePremiere()
    fake.view["display_mode"] = "Red"
    out = helper(fake, "menu_command", {"path": COMPOSITE, "sequence": SEQ, "focus": focus})
    assert (out["route"], out["focus"]["focused"]) == ("native", "program")
    assert fake.bridge_sent == ["uif.window.Program Monitors", "cmd.monitor.output.composite"]
    assert fake.view["display_mode"] == "Composite Video" and fake.fronts == 0


def test_a_program_panel_route_with_no_focus_proof_is_refused_and_sends_nothing(composite_on_program, monkeypatch):
    monkeypatch.setattr(native_registry, "FOCUS_ROUTED", {})
    fake = FakePremiere()
    with pytest.raises(NativeBridgeError, match="denied: unregistered: focus program has no Bridge focus id"):
        helper(fake, "menu_command", {"path": COMPOSITE, "sequence": SEQ, "focus": None})
    assert fake.fronts == 0 and fake.bridge_sent == []


def test_with_no_bridge_loaded_the_menu_fallback_keeps_its_foreground_step():
    fake = FakePremiere()
    fake.playhead = 2 * 254016000000
    with fake.installed():
        out = asyncio.run(fake.premiere("menu_command", {"path": "Sequence > Add Edit to All Tracks", "sequence": SEQ}))
    assert "native_unavailable" in out and fake.fronts == 1 and len(fake.tracks["V1"]) == 2


def test_probe_b2s_scenario_cuts_only_after_timeline_focus_and_keeps_the_foreground(proved_focus):
    fake = FakePremiere()

    def call(command, args):
        if command == "read_timeline":
            return {"tracks": [{"kind": "video" if t[0] == "V" else "audio", "clips": cs} for t, cs in fake.tracks.items()]}
        return helper(fake, command, args)
    rows = focus_scenario.scenario(call, lambda: fake.foreground, lambda w: setattr(fake, "foreground", w), SEQ,
                                   clock=iter(range(100)).__next__, sleep=lambda s: None)
    assert [(r["focus"], r["cut"], r["foreground_kept"], r["pass"]) for r in rows] == [
        ("program", False, True, True), ("timeline", True, True, True),
        ("effect_controls", False, True, True), ("timeline", True, True, True)]
    assert focus_scenario.timeline_foreground_changes(rows) == "0 of 2" and fake.fronts == 0
    assert fake.focus_ids == ["uif.window.Program Monitors", "uif.window.Effect Controls"]
    assert fake.bridge_sent == ["uif.window.Program Monitors", ADD_EDIT_ALL, ADD_EDIT_ALL,
                                "uif.window.Effect Controls", ADD_EDIT_ALL, ADD_EDIT_ALL]


@pytest.mark.parametrize("give_back, passes", [(True, [True, False, True, False]), (False, [True, False, False, False])])
def test_the_scenario_fails_a_step_that_took_the_foreground_and_every_step_it_could_not_give_back(proved_focus, give_back, passes):
    fake = FakePremiere()

    def call(command, args):
        if command == "read_timeline":
            return {"tracks": [{"kind": "video", "clips": fake.tracks["V1"]}]}
        if command == "native_command" and args["focus"] == "timeline":
            fake.bring_to_front(PREMIERE_HWND)
        return helper(fake, command, args)
    front = (lambda w: setattr(fake, "foreground", w)) if give_back else (lambda w: False)
    rows = focus_scenario.scenario(call, lambda: fake.foreground, front, SEQ,
                                   clock=iter(range(100)).__next__, sleep=lambda s: None)
    assert [r["pass"] for r in rows] == passes
    assert focus_scenario.timeline_foreground_changes(rows) == ("2 of 2" if give_back else "1 of 2")


def test_panel_focus_ids_leave_out_the_timeline_and_the_forms_that_misbehaved():
    ids = {s.id for s in native_registry.FOCUS_SPECS.values()}
    assert ids == {"uif.window.Program Monitors", "uif.window.Effect Controls"}
    assert not ids & {"uif.window.Timelines", "uif.window.Timelines.0.0", "uif.window.Program Monitors.0.0",
                      "uif.window.Color Controls.0.0"}
    assert "timeline" not in native_registry.FOCUS_SPECS
