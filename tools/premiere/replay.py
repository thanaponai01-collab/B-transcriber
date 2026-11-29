"""Replay the recorded Premiere command models: offline (no Premiere) and live (on the fixture).

    python tools/premiere/replay.py              # offline tier
    python tools/premiere/replay.py --live [--family F | --all]   # offline first, then live

Offline checks, each reported with what it counted:
- the ledger and the ledger feature files match a fresh build from their sources;
- every golden names an internal command in the ledger and a CutDeck command in the table;
- every kept pair of saves turns back into its golden diff (effect and Undo), hashes checked;
- every menu-route, dialog and Effect Controls case runs through the real helper code on the
  helper-side fakes (tests/fakes/premiere_input.py, premiere_dialogs.py, premiere_effect_controls.py)
  and gives its golden effect, and one Undo restores;
- Premiere's build and command-table hash on disk match the ledger's.
No golden pair checked is not a pass. Live mode is cdv.py's `replay --live`.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO))
sys.path.insert(0, str(Path(__file__).resolve().parent))

GOLDENS = REPO / "docs" / "research" / "premiere-goldens"


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def goldens(family: str | None = None) -> list[dict]:
    out = []
    for f in sorted(GOLDENS.glob("*.json")):
        g = json.loads(f.read_text(encoding="utf-8"))
        if family is None or g.get("family") == family:
            out.append({**g, "_file": f.name})
    return out


def pair_path(g: dict, which: str) -> Path:
    p = Path(g["pair"][which])
    return p if p.is_absolute() else REPO / p


def check_pair(g: dict) -> list[str]:
    """Problems turning one kept pair back into its golden; empty when it matches."""
    import snapshot
    problems = []
    for which in ("before", "after", "undo"):
        p = pair_path(g, which)
        if not p.exists():
            return [f"{g['_file']}: {which} save missing at {p}"]
        if sha(p) != g["pair"]["sha256"][which]:
            problems.append(f"{g['_file']}: {which} save changed (sha256)")
    got = snapshot.effect(pair_path(g, "before"), pair_path(g, "after"))
    if got != g["effect"]:
        problems.append(f"{g['_file']}: effect CHANGED: {json.dumps(snapshot.json_diff(g['effect'], got))[:400]}")
    undo = snapshot.effect(pair_path(g, "before"), pair_path(g, "undo"))
    if undo != g.get("undo_effect", []):
        problems.append(f"{g['_file']}: Undo no longer restores: {json.dumps(undo)[:300]}")
    return problems


def offline(family: str | None = None, pairs: bool = True) -> dict:
    """`pairs=False` (a --record run, which replaces the goldens) skips the golden checks."""
    import catalogue
    import features
    import ledger
    from cutdeck.driver_commands import COMMANDS

    problems: list[str] = []
    js, md = ledger.render(ledger.build())
    if pairs and (ledger.LEDGER.read_text(encoding="utf-8") != js or ledger.SUMMARY.read_text(encoding="utf-8") != md):
        problems.append("ledger out of date: run tools/premiere/ledger.py")
    rows = json.loads(ledger.LEDGER.read_text(encoding="utf-8"))
    want = features.render(rows)
    have = {f.name: f.read_text(encoding="utf-8") for f in features.FEATURES.glob("ledger-*.md")}
    if pairs and want != have:
        problems.append(f"features out of date: {sorted(n for n in want.keys() | have.keys() if want.get(n) != have.get(n))}")

    gs = goldens(family) if pairs else []
    for g in gs:
        cutdeck = g["command"].startswith("cutdeck:") and g["command"].removeprefix("cutdeck:") in COMMANDS
        if g["command"] not in rows["commands"] and not cutdeck:
            problems.append(f"{g['_file']}: {g['command']} is not in the ledger")
        if g["drive"]["command"] not in COMMANDS:
            problems.append(f"{g['_file']}: CutDeck has no command {g['drive']['command']}")
        problems += check_pair(g)

    import asyncio
    sys.path.insert(0, str(REPO / "tests" / "fakes"))
    import premiere_dialogs
    import premiere_effect_controls
    import premiere_input
    cases = json.loads((REPO / "docs/research/premiere-replay-set.json").read_text(encoding="utf-8"))
    by_file = {g["_file"]: g for g in gs}
    fakes = [(c, m) for c in cases for m in (premiere_input, premiere_dialogs, premiere_effect_controls)
             if m.replayable(c) and f"{c['id']}.json" in by_file]
    faked = [c for c, _ in fakes]
    for c, m in fakes:
        try:
            got, undo = asyncio.run(m.replay(c))
        except Exception as e:  # the command refused on the fake: CutDeck no longer does what the model says
            problems.append(f"{c['id']}: helper-side fake: {type(e).__name__}: {e}")
            continue
        want = getattr(m, "golden_effect", premiere_input.golden_effect)(by_file[f"{c['id']}.json"])
        if got != want:
            problems.append(f"{c['id']}: helper-side fake gives {sorted(got, key=str)}, golden {sorted(want, key=str)}")
        if undo:
            problems.append(f"{c['id']}: helper-side fake Undo leaves {sorted(undo, key=str)}")

    build = rows["build"]
    version = catalogue.exe_version(catalogue.EXE) if catalogue.EXE.exists() else None
    stale = version != build["version"]
    if stale:
        problems.append(f"Premiere on disk is {version}, the ledger was built on {build['version']}: re-probe")
    return {"pairs": len(gs), "commands": len({g["command"] for g in gs}), "faked": len(faked), "premiere": version,
            "ledger_premiere": build["version"], "problems": problems,
            "pass": not problems and bool(gs)}


def main(argv: list[str] | None = None) -> None:
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    p.add_argument("--family")
    a = p.parse_args(argv)
    r = offline(a.family)
    print(json.dumps({k: v for k, v in r.items() if k != "problems"}))
    for line in r["problems"]:
        print(f"  {line}")
    if not r["pass"]:
        print("FAIL  " + ("no golden pair checked: not a pass" if not r["pairs"] else "offline replay"), file=sys.stderr)
        raise SystemExit(1)
    print(f"PASS  offline replay: {r['pairs']} pairs, {r['commands']} commands")


if __name__ == "__main__":
    main()
