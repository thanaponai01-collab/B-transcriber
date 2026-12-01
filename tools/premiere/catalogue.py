"""Premiere's internal command catalogue, read from files on disk (no Premiere, no decompiling).

    python tools/premiere/catalogue.py [--out docs/research/premiere-catalogue.json] [--live-menu FILE]

Sources, all plain text shipped with Premiere or written by it:
- Settings/EveScripts/Menus/*.eve (and NewMenus/): every menu Premiere draws, each item's label and
  the internal command it runs (`idName`). PremierePro_MainMenu.eve is the Win32 menu bar.
- Settings/EveScripts/*.adam.eve: dialog and preferences-panel templates, each control in file order.
- The user's active .kys (cutdeck.keys.active_kys): every bindable command per context, bound or not.
- Keyboard Shortcuts/en/Adobe Premiere Pro Defaults.kys: the factory bindings.
- Adobe Premiere Pro.exe: its file version, and the command-name strings it holds (a byte scan).
- --live-menu: a saved premiere_list_menu reply (path, keys, Win32 id), joined to the menu bar by path.

Commands are matched across sources by their internal name (`cmd.sequence.lift`). Counts are kept
per source with their set differences; nothing here claims the sources agree.
"""
from __future__ import annotations

import argparse
import ctypes
import hashlib
import json
import re
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO))

from cutdeck import keys  # noqa: E402

INSTALL = Path(r"C:\Program Files\Adobe\Adobe Premiere Pro 2027")
EXE = INSTALL / "Adobe Premiere Pro.exe"
EVE = INSTALL / "Settings" / "EveScripts"
DEFAULT_KYS = INSTALL / "Keyboard Shortcuts" / "en" / "Adobe Premiere Pro Defaults.kys"
NAME = re.compile(rb"(?:cmd|uif|clip|menu)\.[a-z0-9][a-zA-Z0-9_.]*[a-zA-Z0-9]")
PREFIXES = ("cmd.", "uif.", "clip.", "menu.")
# Live menu lists that hold the user's own file paths: never written to the catalogue.
# Live menu items that hold the user's own data (file paths, sequence names, account): never written.
PRIVATE = re.compile(r"^file > (open recent|import recent file) > |^window > timelines > |^help > sign out|@", re.I)


def _args(text: str, start: int) -> tuple[dict, int]:
    """Parse `key:'value', key: value` up to the matching ')' from text[start] (just after '(')."""
    depth, i, quote, buf = 1, start, None, []
    while depth:
        c = text[i]
        if quote:
            if c == quote:
                quote = None
        elif c in "'\"":
            quote = c
        elif c == "(":
            depth += 1
        elif c == ")":
            depth -= 1
        buf.append(c)
        i += 1
    out = {}
    for m in re.finditer(r"(\w+)\s*:\s*('(?:[^']*)'|\"(?:[^\"]*)\"|[^,]+)", "".join(buf[:-1])):
        out[m.group(1)] = m.group(2).strip().strip("'\"")
    return out, i


def label(zstring: str) -> str:
    """'$$$/Premiere/Menu/X=&Add Edit' -> 'Add Edit' (the & marks the access key; && is a literal &)."""
    text = zstring.split("=", 1)[-1]
    return text.replace("&&", "\0").replace("&", "").replace("\0", "&")


def parse_menu(text: str) -> list[dict]:
    """Every leaf of an .eve menu: its path of labels, command name and conditions."""
    items, stack, i = [], [], 0
    pattern = re.compile(r"\bmenu\(|\}")
    while (m := pattern.search(text, i)):
        if m.group() == "}":
            if stack:
                stack.pop()
            i = m.end()
            continue
        args, i = _args(text, m.end())
        rest = text[i:].lstrip()
        name = label(args["text"]) if "text" in args else None
        if rest.startswith("{"):
            stack.append(name)
            i = text.index("{", i) + 1
            continue
        if name is not None:
            command = args.get("idName") or (f"id:{args['id']}" if "id" in args else None)
            items.append({"path": " > ".join([s for s in stack if s] + [name]), "command": command,
                          "zstring": args["text"].split("=", 1)[0],
                          **{k: args[k] for k in ("condition", "betafeature") if k in args}})
    return items


WIDGETS = re.compile(r"\b(inline_edit_number|edit_number|edit_text|checkbox|radio_button|popup|"
                     r"slider|button|timecode\w*|color_picker|static_text|list\w*)\(")


def parse_dialog(text: str) -> dict:
    """A dialog template: its title and each control (type, identifier, label) in file order."""
    title = re.search(r"view\s+\w+\(\s*name\s*:\s*'([^']*)'", text)
    controls = []
    for m in WIDGETS.finditer(text):
        args, _ = _args(text, m.end())
        if not args.get("identifier") and not args.get("name"):
            continue
        controls.append({"type": m.group(1), "identifier": args.get("identifier"),
                         "label": label(args["name"]) if "name" in args else None,
                         **{k: args[k] for k in ("bind", "value", "min_max_filter") if k in args}})
    return {"title": label(title.group(1)) if title else None, "controls": controls}


def exe_version(path: Path) -> str | None:
    v = ctypes.windll.version
    size = v.GetFileVersionInfoSizeW(str(path), None)
    if not size:
        return None
    buf = ctypes.create_string_buffer(size)
    v.GetFileVersionInfoW(str(path), 0, size, buf)
    ptr, n = ctypes.c_void_p(), ctypes.c_uint()
    if not v.VerQueryValueW(buf, "\\", ctypes.byref(ptr), ctypes.byref(n)):
        return None
    ms, ls = ctypes.cast(ptr.value + 8, ctypes.POINTER(ctypes.c_uint32))[0:2]
    return f"{ms >> 16}.{ms & 0xFFFF}.{ls >> 16}.{ls & 0xFFFF}"


def exe_names(path: Path) -> set[str]:
    """Command-name strings in the exe, ASCII and UTF-16LE, read in chunks."""
    found, tail, chunk = set(), b"", 64 << 20
    with path.open("rb") as f:
        while block := f.read(chunk):
            data = tail + block
            found.update(m.decode() for m in NAME.findall(data))
            wide = re.findall(rb"(?:(?:cmd|uif|clip|menu)\x00\.\x00(?:[a-zA-Z0-9_.]\x00){2,})", data)
            found.update(w.decode("utf-16le") for w in wide)
            tail = data[-256:]
    return {n.rstrip(".") for n in found}


def kys_table(path: Path) -> dict[str, list[dict]]:
    """command -> its entries in a .kys, bound or not (Premiere writes every bindable command)."""
    out: dict[str, list[dict]] = {}
    for mode_el in ET.parse(path).getroot().find("shortcuts"):
        for ctx in mode_el:
            for item in ctx:
                name = item.findtext("commandname")
                if not item.tag.startswith("item") or not name:
                    continue
                code = int(item.findtext("virtualkey") or 0)
                bound = keys.Shortcut(name, "", *(item.findtext(f"modifier.{m}") == "true" for m in ("ctrl", "shift", "alt")), code)
                out.setdefault(name, []).append({"mode": mode_el.tag.removeprefix("mode."),
                                                 "context": ctx.tag.removeprefix("context."),
                                                 "keys": bound.keys() if code else None})
    return out


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def build(live_menu: Path | None) -> dict:
    menus = {}
    for folder in ("Menus", "NewMenus"):
        for f in sorted((EVE / folder).glob("*.eve")):
            menus[f"{folder}/{f.stem}"] = parse_menu(f.read_text(encoding="utf-8-sig", errors="replace"))
    dialogs = {f.name.removesuffix(".adam.eve"): parse_dialog(f.read_text(encoding="utf-8-sig", errors="replace"))
               for f in sorted(EVE.glob("*.adam.eve"))}
    user_kys = keys.active_kys()
    user, factory = kys_table(user_kys), kys_table(DEFAULT_KYS)
    in_exe = exe_names(EXE)

    live = {}
    if live_menu:
        reply = json.loads(live_menu.read_text(encoding="utf-8"))
        for it in (reply.get("result") or reply)["items"]:
            if not PRIVATE.match(it["path"]):
                live[it["path"].lower()] = it

    commands: dict[str, dict] = {}

    def row(name: str) -> dict:
        return commands.setdefault(name, {"display": None, "menu_bar": [], "other_menus": [], "keys": [],
                                          "factory_keys": [], "in_exe": name in in_exe})

    for surface, items in menus.items():
        for it in items:
            if not it["command"] or it["command"] == "cmd.placeholder":
                continue
            r = row(it["command"])
            entry = {"surface": surface, "path": it["path"],
                     **{k: it[k] for k in ("condition", "betafeature") if k in it}}
            if surface == "Menus/PremierePro_MainMenu":
                hit = live.get(it["path"].lower())
                if hit:
                    entry.update(id=hit["id"], live_keys=hit.get("keys"))
                r["menu_bar"].append(entry)
                r["display"] = r["display"] or it["path"].rsplit(" > ", 1)[-1]
            else:
                r["other_menus"].append(entry)
    bar_paths = {it["path"].lower() for it in menus["Menus/PremierePro_MainMenu"] if it["command"]}
    # A live item missing from the menu-bar .eve: join it to a unique .eve item anywhere whose path
    # ends with the same last two labels (shared submenus such as Graphics > Align), else its own row.
    tails: dict[str, set[str]] = {}
    for items in menus.values():
        for it in items:
            if it["command"] and it["command"] != "cmd.placeholder":
                tails.setdefault(" > ".join(it["path"].lower().split(" > ")[-2:]), set()).add(it["command"])
    for low, it in live.items():
        if low in bar_paths:
            continue
        found = tails.get(" > ".join(low.split(" > ")[-2:]), set())
        entry = {"surface": "live", "path": it["path"], "id": it["id"], "live_keys": it.get("keys")}
        if len(found) == 1:
            row(next(iter(found)))["menu_bar"].append({**entry, "join": "path-tail"})
        else:
            row(f"menu:{it['path']}")["menu_bar"].append(entry)
    for name, binds in user.items():
        row(name)["keys"] = binds
    # A joined live item whose shortcut text disagrees with that command's .kys keys was joined to
    # the wrong command (labels renamed in prefs, items added at runtime): give it its own row.
    def keyset(text: str) -> frozenset:
        return frozenset(text.split("+"))
    owners: dict[frozenset, set[str]] = {}
    for n, r in commands.items():
        for k in r["keys"]:
            if k["keys"]:
                owners.setdefault(keyset(k["keys"]), set()).add(n)
    for name in [n for n in commands if not n.startswith("menu:")]:
        r, bound = commands[name], {keyset(k["keys"]) for k in commands[name]["keys"] if k["keys"]}
        for e in list(r["menu_bar"]):
            live_owner = owners.get(keyset(e["live_keys"]), set()) if e.get("live_keys") else set()
            if e.get("live_keys") and ((bound and keyset(e["live_keys"]) not in bound)
                                       or (not bound and live_owner - {name})):
                r["menu_bar"].remove(e)
                row(f"menu:{e['path']}")["menu_bar"].append({**e, "surface": "live", "join": "shortcut-mismatch",
                                                             "eve_command": name})
                r["display"] = r["menu_bar"][0]["path"].rsplit(" > ", 1)[-1] if r["menu_bar"] else None
    for name, binds in factory.items():
        row(name)["factory_keys"] = [b for b in binds if b["keys"]]

    sets = {
        "menu_bar": {n for n, r in commands.items() if r["menu_bar"] and not n.startswith("menu:")},
        "live_only_menu": {n for n in commands if n.startswith("menu:")},
        "other_menus": {n for n, r in commands.items() if r["other_menus"]},
        "user_kys": set(user),
        "factory_kys_bound": {n for n, b in factory.items() if any(x["keys"] for x in b)},
        "exe": {n for n in in_exe if n.startswith(PREFIXES)},
    }
    named = {n for n in commands if not n.startswith(("menu:", "id:"))}
    table_hash = hashlib.sha256("\n".join(sorted(sets["exe"] | named)).encode()).hexdigest()
    return {
        "build": {"exe": str(EXE), "version": exe_version(EXE), "exe_size": EXE.stat().st_size,
                  "command_table_hash": table_hash},
        "sources": {"user_kys": user_kys.name, "user_kys_sha256": sha(user_kys),
                    "main_menu_sha256": sha(EVE / "Menus" / "PremierePro_MainMenu.eve"),
                    "live_menu": live_menu.name if live_menu else None},
        "counts": {
            **{k: len(v) for k, v in sets.items()},
            "all_named": len(named),
            "exe_only": len(sets["exe"] - named),
            "named_not_in_exe": len(named - sets["exe"]),
            "user_kys_not_in_menus": len(sets["user_kys"] - sets["menu_bar"] - sets["other_menus"]),
            "menu_bar_not_in_user_kys": len(sets["menu_bar"] - sets["user_kys"]),
            "live_menu_items": len(live),
            "live_menu_joined": len(live) - len(sets["live_only_menu"]),
            "live_keys_agree": sum(1 for n, r in commands.items() if not n.startswith("menu:")
                                   for e in r["menu_bar"] if e.get("live_keys") and r["keys"]),
            "live_keys_mismatch_demoted": sum(1 for r in commands.values() for e in r["menu_bar"]
                                              if e.get("join") == "shortcut-mismatch"),
            "menu_bar_leaves": len(bar_paths),
            "dialogs": len(dialogs),
        },
        "commands": dict(sorted(commands.items())),
        "exe_only": sorted(sets["exe"] - named),
        "dialogs": dialogs,
    }


def main(argv: list[str] | None = None) -> None:
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    p.add_argument("--out", type=Path, default=REPO / "docs" / "research" / "premiere-catalogue.json")
    p.add_argument("--live-menu", type=Path)
    a = p.parse_args(argv)
    cat = build(a.live_menu)
    a.out.parent.mkdir(parents=True, exist_ok=True)
    a.out.write_text(json.dumps(cat, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    print(json.dumps({"build": cat["build"], "counts": cat["counts"]}, indent=1))


if __name__ == "__main__":
    main()
