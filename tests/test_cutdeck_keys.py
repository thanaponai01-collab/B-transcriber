"""Keyboard route (cutdeck/keys.py): .kys parsing, which binding is pressed, and the focus guard."""
import asyncio

import pytest

from cutdeck import keys, menu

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
    monkeypatch.setattr(keys, "focus_panel", lambda panel: pytest.fail("timeline focus goes through the menu"))
    monkeypatch.setattr(menu, "invoke", lambda path, front=False: posted.append(path) or {})
    monkeypatch.setattr(keys, "focus_settled", lambda: 0.0)  # no real Premiere focus to wait for
    monkeypatch.setattr(keys, "press_command", lambda command: pressed.append(command) or {"command": command})
    ok = FakeBackend(["Edit", "Edit"])
    out = asyncio.run(keys.run_command(ok.premiere, "cmd.edit.rippledelete", "timeline", "Edit"))
    assert pressed == ["cmd.edit.rippledelete"] and out["sequence"] == "Edit"
    assert ok.calls[0] == ("open_sequence", {"sequence": "Edit"})
    assert posted == ["Window > Timelines > Edit"]  # the named timeline, never a cycling key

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


def _focus_sequence(monkeypatch, focuses):
    """focus_settled reads Premiere's keyboard focus from these hwnds in turn (the last one repeats).
    1 is the main window; 7 and 8 are panel windows."""
    from types import SimpleNamespace
    from cutdeck import screenshot
    seq = iter(focuses)
    last = [None]

    def info(hwnd):
        last[0] = next(seq, last[0])
        return SimpleNamespace(hwndFocus=last[0])
    monkeypatch.setattr(screenshot, "premiere_window", lambda: 1)
    monkeypatch.setattr(keys, "_thread_info", info)
    monkeypatch.setattr(keys, "_class", lambda h: "Premiere Pro" if h == 1 else "DroverLord - Window Class")


def test_focus_settles_once_focus_left_the_main_window_and_stays_on_a_panel(monkeypatch):
    # live 2026-11-29: old panel -> main window -> a passing panel -> the timeline's own window
    _focus_sequence(monkeypatch, [7, 7, 1, 1, 8, 7])
    assert keys.focus_settled(timeout_s=0.4) < 0.2


def test_focus_waits_the_full_time_when_focus_never_passes_the_main_window(monkeypatch):
    _focus_sequence(monkeypatch, [7])
    assert keys.focus_settled(timeout_s=0.1) >= 0.1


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
