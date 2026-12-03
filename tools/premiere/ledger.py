"""The Premiere coverage ledger: one row per internal command, every route to it, and what is proven.

    python tools/premiere/ledger.py [--log PATH] [--check]

Reads the catalogue (tools/premiere/catalogue.py), docs/PREMIERE_FACTS.md, the usage frozen from the
helper's command log (--refresh-usage), the projects' workflow logs and the native proofs
(docs/research/native-proofs.json, cutdeck/native_registry.py). Writes
docs/research/premiere-coverage-ledger.json and its summary .md. A re-run keeps each row's
measured `model` (written by probes and the live replay), so it converges. `proof` is read from the
proofs file every run, never carried over, and a command with a proof that routes gets the `native`
route.

Statuses, decided in this order:
- REFUSED-by-rule: CutDeck never runs it (quit/close/open/export/save-as, Help, the AI Assistant,
  the MCP server, anything that spends Adobe credits, anything that writes preferences or workspaces,
  switching to another project).
- LIVE-MODELLED: a golden diff is recorded (`model.golden`) and the replay can run it.
- LIVE: a FACTS row says WORKS for it through a CutDeck route.
- DID-NOTHING: FACTS rows record it returning and doing nothing, and none says WORKS.
- GAP: a route reaches it (menu bar id, or a pressable shortcut) but nothing is proven.
- lead-only: no route an agent can take today (a context menu, an unbound name, a string in the exe).
`--check` exits 1 when the files on disk differ from a fresh build (the offline replay runs it).
"""
from __future__ import annotations

import argparse
import collections
import dataclasses
import json
import re
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO))

from cutdeck import keys, menu, native_registry  # noqa: E402

CATALOGUE = REPO / "docs" / "research" / "premiere-catalogue.json"
LEDGER = REPO / "docs" / "research" / "premiere-coverage-ledger.json"
SUMMARY = REPO / "docs" / "research" / "premiere-coverage-ledger.md"
USAGE = REPO / "docs" / "research" / "premiere-usage.json"  # frozen from the log by --refresh-usage
FACTS = REPO / "docs" / "PREMIERE_FACTS.md"
LOG = Path(r"E:\Me\5.Claude\Transcriber_v2\output\premiere\premiere_commands.jsonl")
STATUSES = ("LIVE-MODELLED", "LIVE", "DID-NOTHING", "REFUSED-by-rule", "GAP", "lead-only")

# The user's rules: never run for an agent, whatever the route (CLAUDE.md rule 2; user 2026-11-26,
# 2026-11-29): the AI Assistant, the MCP server, anything that spends Adobe credits; quit, close,
# open, import, export and save-as dialogs on projects.
# Credit features named by Premiere's own files: EnhanceAudioCreditDialog.adam.eve (Enhance
# Speech/Audio), Generative Extend and Variations, the caption-translation dialogs.
AI_RULE = re.compile(r"assistant|agents|mcp|genai|generative|genextend|genvariations|enhancespeech|"
                     r"enhanceaudio|translat|credit|firefly|hslscript", re.I)
USER_RULE_NAME = re.compile(r"\.export|export\.|exportcube|exportlook|\.exit$|\.quit|file\.close|closeall|"
                            r"openproject|file\.open|openproduction|saveas|savecopy|saveastemplate|revert|"
                            r"file\.import|importfrom", re.I)
USER_RULE_PATH = re.compile(r"^File > (Exit|Quit|Close|Open|Export|Save As|Save a Copy|Revert|Import)"
                            # Preferences and workspaces are read-only (user rule). Each View toggle's state is a key in
                            # the Prefs file (round 26): Monitor.DMRulers, FE.Prefs.Monitor.GuidesEnabled,
                            # kToggleDMSnapDecal, BE.Prefs.VolumeWaveformScaling, monitor.program.spatial.zoom.
                            r"|^View > (Show Rulers|Show Guides|Lock Guides|Snap in Program Monitor|Dynamic Audio Waveforms|Magnification >)"
                            # Round 29: TL.PREFLinkedSelectionState, FE.Prefs.Timeline.SequenceMarker.Ripple.Mode.
                            r"|^Sequence > Linked Selection$|^Markers > Ripple Sequence Markers$"
                            r"|^Window > Workspaces >|^Window > Mode > (Export|Import)"
                            r"|^Window > Projects >"  # makes another (the user's) project active
                            r"|^Help >|^Premiere > (Preferences|Keyboard Shortcuts|About)|^Edit > Preferences >"
                            # Adobe cloud and other apps: Team Projects, Audition, Photoshop
                            r"|^Edit > Team Project >|^Edit > Edit in Adobe", re.I)
FACT_ROW = re.compile(r"^\|([^|]+)\|([^|]+)\|(.*)\|\s*$")
NAME = re.compile(r"\b(?:cmd|uif|clip)\.[a-z0-9][a-zA-Z0-9_.]*[a-zA-Z0-9]")
NOTHING = re.compile(r"did nothing|no-op|nothing happened|silent no-op", re.I)


def facts_rows(text: str) -> list[dict]:
    """Every FACTS table row: its line, subject cell, status cell and the whole row text."""
    rows, lines = [], text.splitlines()
    for n, line in enumerate(lines, 1):
        m = FACT_ROW.match(line)
        header = n < len(lines) and re.match(r"^\|[\s:-]+\|", lines[n])
        if m and not header and not set(m.group(2).strip()) <= set("-: "):
            rows.append({"line": n, "subject": m.group(1).strip(), "status": m.group(2).strip(), "text": line})
    return rows


def menu_refs(text: str, paths: list[str]) -> set[str]:
    """Menu-bar paths named in a FACTS row, longest first so 'Add Edit to All Tracks' is not 'Add Edit'."""
    found, rest = set(), text
    for path in paths:
        pattern = re.compile(r"(?<![\w>])" + re.escape(path) + r"(?!\w)", re.I)
        if pattern.search(rest):
            found.add(path)
            rest = pattern.sub("\0", rest)
    return found


def usage(log: Path, path_to_command: dict[str, str]) -> tuple[collections.Counter, collections.Counter]:
    """(internal command -> calls through menu_command/key_command, CutDeck command -> calls)."""
    internal, cutdeck = collections.Counter(), collections.Counter()
    if not log.exists():
        return internal, cutdeck
    for line in log.open(encoding="utf-8"):
        try:
            rec = json.loads(line)
        except ValueError:
            continue
        if rec.get("event") != "start":
            continue
        name, args = rec.get("command"), rec.get("args") or {}
        cutdeck[name] += 1
        if name == "menu_command" and isinstance(args.get("path"), str):
            want = " > ".join(p.strip().lower() for p in args["path"].split(">"))
            internal[path_to_command.get(want, f"menu:{args['path']}")] += 1
        elif name == "key_command" and isinstance(args.get("command"), str):
            internal[args["command"]] += 1
    return internal, cutdeck


def workflow_mentions(paths: dict[str, str]) -> collections.Counter:
    """Internal command -> how often the projects' notes name it (by cmd name or menu path)."""
    out = collections.Counter()
    for f in (REPO / "projects").rglob("*.md"):
        text = f.read_text(encoding="utf-8", errors="replace")
        for name in NAME.findall(text):
            out[name] += 1
        for path, command in paths.items():
            if " > " in path and path in text:
                out[command] += text.count(path)
    return out


def family(name: str, row: dict) -> str:
    if row["menu_bar"]:
        return row["menu_bar"][0]["path"].split(" > ")[0].lower().replace(" ", "-")
    if row["keys"]:
        return row["keys"][0]["context"].replace(".", "-") or "global"
    return "other"


def refresh_usage(log: Path) -> dict:
    cat = json.loads(CATALOGUE.read_text(encoding="utf-8"))["commands"]
    paths = {e["path"].lower(): name for name, r in cat.items() for e in r["menu_bar"]}
    internal, cutdeck = usage(log, paths)
    frozen = {"log_lines": sum(1 for _ in log.open(encoding="utf-8")) if log.exists() else 0,
              "internal": dict(internal.most_common()), "cutdeck": dict(cutdeck.most_common()),
              "notes": dict(workflow_mentions({e["path"]: name for name, r in cat.items()
                                               for e in r["menu_bar"]}).most_common())}
    USAGE.write_text(json.dumps(frozen, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    return frozen


# Window-menu items named after the project's own sequences or the open projects: one item per name,
# so one ledger row per list, not per name (round 27).
DYNAMIC = re.compile(r"^menu:Window > (Timelines|Program Monitor|Source Monitor|Reference Monitor|Audio Track Mixer|Projects) > ")


def fold_dynamic(commands: dict) -> dict:
    out: dict = {}
    for name, r in commands.items():
        m = DYNAMIC.match(name)
        if not m:
            out[name] = r
            continue
        key = f"menu:Window > {m.group(1)} > <{'project' if m.group(1) == 'Projects' else 'sequence'}>"
        row = out.setdefault(key, {**r, "menu_bar": [], "other_menus": [], "keys": []})
        row["menu_bar"] += r["menu_bar"]
        row["other_menus"] += r["other_menus"]
        row["keys"] += r["keys"]
    return out


COMMENT = re.compile(r"#\{comment\}.*?(?= > |$)")  # translator notes the binary's string table keeps in a path


def merge_menu_rows(commands: dict) -> tuple[dict, dict]:
    """Strip translator notes from paths, then fold each `menu:<path>` row (a live menu item no command
    name matched) into the command whose cleaned path it is. Returns the rows and {old name: new name}."""
    out: dict = {}
    for name, r in commands.items():
        seen, menu_bar = set(), []
        for e in sorted(r["menu_bar"], key=lambda e: "id" not in e):  # an entry with a live id first
            e = {**e, "path": COMMENT.sub("", e["path"])}
            if e["path"] not in seen:
                seen.add(e["path"])
                menu_bar.append(e)
        out[name] = {**r, "menu_bar": menu_bar}
    by_path = {e["path"]: name for name, r in out.items() if not name.startswith("menu:") for e in r["menu_bar"]}
    aliases = {}
    for name in [n for n in out if n.startswith("menu:")]:
        target = by_path.get(name.removeprefix("menu:"))
        if target:
            r = out.pop(name)
            have = {e["path"] for e in out[target]["menu_bar"]}
            live = [e for e in r["menu_bar"] if e["path"] in have and "id" in e]
            out[target]["menu_bar"] = live + [e for e in out[target]["menu_bar"] if not any(l["path"] == e["path"] for l in live)]                 + [e for e in r["menu_bar"] if e["path"] not in have]
            aliases[name] = target
    return out, aliases


def build() -> dict:
    cat = json.loads(CATALOGUE.read_text(encoding="utf-8"))
    old = json.loads(LEDGER.read_text(encoding="utf-8"))["commands"] if LEDGER.exists() else {}
    commands, aliases = merge_menu_rows(fold_dynamic(cat["commands"]))
    path_to_command = {e["path"].lower(): name for name, r in commands.items() for e in r["menu_bar"]}
    display_paths = {e["path"]: name for name, r in commands.items() for e in r["menu_bar"]}
    ordered_paths = sorted((p for p in display_paths if " > " in p), key=len, reverse=True)

    facts: dict[str, list[dict]] = collections.defaultdict(list)
    for fr in facts_rows(FACTS.read_text(encoding="utf-8")):
        # A row proves only what its subject cell names; a mention elsewhere in the row is a reference.
        subject = set(NAME.findall(fr["subject"])) | {display_paths[p] for p in menu_refs(fr["subject"], ordered_paths)}
        names = set(NAME.findall(fr["text"])) | {display_paths[p] for p in menu_refs(fr["text"], ordered_paths)}
        for n in names:
            if n in commands:
                facts[n].append({"subject": fr["subject"][:90], "status": fr["status"] if n in subject else "MENTION",
                                 "did_nothing": n in subject and bool(NOTHING.search(fr["text"]))})

    frozen = json.loads(USAGE.read_text(encoding="utf-8"))
    goldens = {}
    for f in sorted((REPO / "docs" / "research" / "premiere-goldens").glob("*.json")):
        g = json.loads(f.read_text(encoding="utf-8"))
        goldens.setdefault(aliases.get(g["command"], g["command"]), []).append((f.name, g))
    calls = frozen["internal"]
    proofs = native_registry.load_proofs()
    proof_of = {p.id: dataclasses.asdict(p) for p in proofs.values()}
    native = native_registry.routed(proofs)
    mentions = frozen["notes"]
    rows = {}
    for name, r in commands.items():
        paths = [e["path"] for e in r["menu_bar"]] + [e["path"] for e in r["other_menus"]]
        pressable = [k for k in r["keys"] if k["keys"]]
        routes = {}
        if any("id" in e for e in r["menu_bar"]):
            routes["menu"] = [{"path": e["path"], "id": e["id"]} for e in r["menu_bar"] if "id" in e]
        if pressable:
            routes["keys"] = pressable
        if name in native:
            routes["native"] = [{"context": native[name].spec.context, "command": name}]
        if r["other_menus"]:
            routes["context_menu"] = [f'{e["surface"].split("/")[-1]}: {e["path"]}' for e in r["other_menus"]]
        refused = (AI_RULE.search(name) or USER_RULE_NAME.search(name)
                   or any(AI_RULE.search(p) or USER_RULE_PATH.search(p) for p in paths)
                   or any("betafeature" in e and AI_RULE.search(e["betafeature"])
                          for e in r["menu_bar"] + r["other_menus"]))
        # CutDeck's own guards (not the user's rules): name them, never count them as Premiere limits.
        guards = [g for g, hit in (("menu.BLOCKED", any(menu.BLOCKED.search(p) for p in paths)),
                                   ("keys.BLOCKED", bool(keys.BLOCKED.search(name)))) if hit]
        prior = old.get(name, {})
        model = prior.get("model") or {"preconditions": None, "effect": None, "undo": None, "cost": None,
                                       "golden": None}
        if name in goldens:
            model = golden_model(*goldens[name][0])
        rows_facts = facts.get(name, [])
        works = [f for f in rows_facts if f["status"].upper().startswith("WORKS")]
        if refused:
            status = "REFUSED-by-rule"
        elif model.get("golden"):
            status = "LIVE-MODELLED"
        elif works:
            status = "LIVE"
        elif any(f["did_nothing"] for f in rows_facts):
            status = "DID-NOTHING"
        elif "menu" in routes or "keys" in routes:
            status = "GAP"
        else:
            status = "lead-only"
        rows[name] = {
            "display": r["display"], "family": family(name, r), "status": status, "routes": routes,
            "guards": guards,
            "in_exe": r["in_exe"], "rebound": sorted({k["keys"] for k in pressable} -
                                                     {k["keys"] for k in r["factory_keys"]}),
            "facts": [f"{f['status']}: {f['subject']}" for f in rows_facts],
            "usage": {"calls": calls.get(name, 0), "notes": mentions.get(name, 0)},
            "model": model,
            "proof": proof_of.get(name),
        }
    totals = collections.Counter(r["status"] for r in rows.values())
    # CutDeck commands that set panel values (Effect Controls) reach no single internal command:
    # their goldens are listed apart, never counted in the internal-command totals.
    values = {f: golden_model(f, g) | {"command": c, "family": g["family"]}
              for c, gs in goldens.items() if c.startswith("cutdeck:") for f, g in gs}
    return {"build": cat["build"], "totals": {s: totals.get(s, 0) for s in STATUSES},
            "cutdeck_calls": frozen["cutdeck"], "value_goldens": values, "commands": dict(sorted(rows.items()))}


def golden_model(file: str, g: dict) -> dict:
    """A command's model, read from its golden: the setup it needs, what it changed, what one Undo left."""
    route = g["drive"]["command"]
    pre = [s["command"] for s in g.get("setup", [])]
    if "focus" in g["drive"].get("args", {}):
        pre.append(f"focus={g['drive']['args']['focus']}")
    kinds = collections.Counter(e["kind"] for e in g["effect"])
    return {"preconditions": pre,
            "effect": {"changes": len(g["effect"]), **dict(sorted(kinds.items())),
                       "fields": sorted({f for e in g["effect"] for f in e.get("fields", [])}),
                       "timeline": len(g.get("timeline_effect", []))},
            "undo": "restores all" if not g["undo_effect"] else f"{len(g['undo_effect'])} changes left",
            "cost": {"seconds": g["seconds"], "route": route},
            "golden": file}


def ranked(ledger: dict, n: int = 40) -> list[tuple[str, dict]]:
    """Commands not yet modelled, most used first (calls, then notes)."""
    todo = [(k, r) for k, r in ledger["commands"].items()
            if r["status"] not in ("LIVE-MODELLED", "REFUSED-by-rule")]
    return sorted(todo, key=lambda kr: (-score(kr[1]), kr[0]))[:n]


def score(r: dict) -> int:
    """Real use: an agent's call 3, a mention in the editing notes 2, a key the user rebound 2."""
    return 3 * r["usage"]["calls"] + 2 * r["usage"]["notes"] + 2 * bool(r["rebound"])


def summary(ledger: dict) -> str:
    b, t = ledger["build"], ledger["totals"]
    lines = ["# Premiere coverage ledger", "",
             "Generated by `python tools/premiere/ledger.py` from `premiere-catalogue.json`, "
             "`docs/PREMIERE_FACTS.md` and the command log. Do not edit by hand.", "",
             f"Premiere {b['version']}, command table `{b['command_table_hash'][:16]}`.", "",
             "| Status | Commands |", "| --- | --- |"]
    lines += [f"| {s} | {n} |" for s, n in t.items()]
    lines += [f"| total | {sum(t.values())} |", "", "## Most used, not yet modelled", "",
              "| Command | Display | Status | Calls | Notes | Rebound |", "| --- | --- | --- | --- | --- | --- |"]
    lines += [f"| `{k}` | {r['display'] or ''} | {r['status']} | {r['usage']['calls']} | {r['usage']['notes']} "
              f"| {', '.join(r['rebound'])} |" for k, r in ranked(ledger, 30)]
    lines += ["", "## Panel-value commands with goldens (not in the totals)", "",
              "| Golden | Command | Preconditions | Changes | Undo |", "| --- | --- | --- | --- | --- |"]
    lines += [f"| `{f}` | `{m['command']}` | {', '.join(m['preconditions']) or '-'} | {m['effect']['changes']} "
              f"| {m['undo']} |" for f, m in ledger["value_goldens"].items()]
    lines += ["", "## CutDeck commands by agent calls", "", "| Command | Calls |", "| --- | --- |"]
    lines += [f"| `{k}` | {n} |" for k, n in list(ledger["cutdeck_calls"].items())[:20]]
    return "\n".join(lines) + "\n"


def render(ledger: dict) -> tuple[str, str]:
    return json.dumps(ledger, indent=1, ensure_ascii=False) + "\n", summary(ledger)


def main(argv: list[str] | None = None) -> None:
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    p.add_argument("--log", type=Path, default=LOG)
    p.add_argument("--refresh-usage", action="store_true", help="re-read the command log into premiere-usage.json")
    p.add_argument("--check", action="store_true", help="exit 1 if the ledger files are out of date")
    a = p.parse_args(argv)
    if a.refresh_usage or not USAGE.exists():
        refresh_usage(a.log)
    js, md = render(build())
    if a.check:
        stale = [f.name for f, want in ((LEDGER, js), (SUMMARY, md))
                 if not f.exists() or f.read_text(encoding="utf-8") != want]
        if stale:
            print(f"FAIL ledger out of date: {', '.join(stale)} (run tools/premiere/ledger.py)", file=sys.stderr)
            raise SystemExit(1)
        return
    LEDGER.write_text(js, encoding="utf-8")
    SUMMARY.write_text(md, encoding="utf-8")
    print(md)


if __name__ == "__main__":
    main()
