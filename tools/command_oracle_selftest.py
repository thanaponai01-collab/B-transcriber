"""Does the command oracle see a change? Mutate the argument checks of a copy of the baseline table
(the operators of tools/debloat/mutants.py) and count the mutants the oracle flags.

    python tools/command_oracle_selftest.py BASE_ROOT INPUTS.jsonl [...] --jobs DIR [--sample N] [--seed S] > selftest.json

Only inputs of the commands whose prepare reaches the mutated function (by name, within the table
files) are sent, so each mutant costs seconds.
"""
from __future__ import annotations

import argparse
import ast
import copy
import json
import random
import shutil
import sys
import tempfile
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parent / "debloat"))
import command_oracle  # noqa: E402
from mutants import Replace, sites  # noqa: E402

FILES = ["cutdeck/driver_commands.py", "cutdeck/commands/core.py", "cutdeck/commands/dialog.py",
         "cutdeck/commands/hks.py", "cutdeck/commands/pieces.py", "cutdeck/commands/rough_cut.py"]
HELPERS = {"_sequence", "_clip_ids", "_ticks", "_range_arguments", "_seconds_to_ticks", "_param_value",
           "_one_line", "_focus_arguments", "check_preset"}


def call_graph(base: Path) -> dict[str, set[str]]:
    calls = defaultdict(set)
    for rel in FILES:
        for fn in ast.walk(ast.parse((base / rel).read_text(encoding="utf-8"))):
            if isinstance(fn, ast.FunctionDef):
                calls[fn.name] |= {n.id for n in ast.walk(fn) if isinstance(n, ast.Name)}
    return calls


def reaches(calls, start: str, target: str) -> bool:
    seen, todo = set(), [start]
    while todo:
        f = todo.pop()
        if f == target:
            return True
        if f not in seen:
            seen.add(f)
            todo += [g for g in calls.get(f, ()) if g in calls]
    return False


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("base", type=Path)
    ap.add_argument("inputs", type=Path, nargs="+")
    ap.add_argument("--jobs", type=Path)
    ap.add_argument("--sample", type=int, default=0)
    ap.add_argument("--seed", type=int, default=0, help="which random sample; a new seed checks inputs not tuned to the last one")
    ap.add_argument("--line", nargs="*", default=[], help="only these file:line sites, e.g. cutdeck/driver_commands.py:165")
    args = ap.parse_args()
    base = args.base.resolve()
    inputs = command_oracle.read_inputs(args.inputs)
    sys.path[:0] = [str(base), str(command_oracle.ROOT)]
    from cutdeck.driver_commands import COMMANDS
    prepare_of = {n: c.prepare.__name__ for n, c in COMMANDS.items()}
    calls = call_graph(base)
    all_sites = []
    for rel in FILES:
        tree = ast.parse((base / rel).read_text(encoding="utf-8"))
        funcs = {f.name for f in ast.walk(tree) if isinstance(f, ast.FunctionDef)
                 and (f.name.endswith("_arguments") or f.name in HELPERS)}
        all_sites += [(rel, i, node.lineno, type(node).__name__, qual)
                      for i, (node, qual) in enumerate(sites(tree, funcs))]
    if args.line:
        all_sites = [s for s in all_sites if f"{s[0]}:{s[2]}" in args.line]
    chosen = random.Random(args.seed).sample(all_sites, args.sample) if args.sample else all_sites
    out = []
    with tempfile.TemporaryDirectory(prefix="oracle-mut-") as tmp:
        mut = Path(tmp) / "root"
        shutil.copytree(base, mut)
        for rel, i, line, kind, qual in chosen:
            fn = qual.split(".")[-1]
            tree = ast.parse((base / rel).read_text(encoding="utf-8"))
            funcs = {f.name for f in ast.walk(tree) if isinstance(f, ast.FunctionDef)
                     and (f.name.endswith("_arguments") or f.name in HELPERS)}
            mt = copy.deepcopy(tree)
            sites(mt, funcs)[i][0]._mutant = True
            (mut / rel).write_text(ast.unparse(Replace(None).visit(mt)), encoding="utf-8")
            commands = {n for n, p in prepare_of.items() if reaches(calls, p, fn)}
            sent = [r for r in inputs if r["command"] in commands]
            report = command_oracle.run(base, mut, sent, args.jobs)
            flagged = bool(report["diffs"] or report["table_diff"])
            out.append({"id": f"{rel}:{line}:{kind}:{qual}", "commands": len(commands), "inputs": len(sent),
                        "flagged": flagged, "wording_only": len(report["wording"]),
                        "example": (report["diffs"] or [None])[0]})
            print(f"{rel}:{line} {kind} {qual}: {'FLAGGED' if flagged else 'missed'} ({len(sent)} inputs)",
                  file=sys.stderr, flush=True)
            shutil.copy(base / rel, mut / rel)
    flagged = sum(o["flagged"] for o in out)
    json.dump({"mutants": len(out), "flagged": flagged, "missed": [o for o in out if not o["flagged"]],
               "all": out}, sys.stdout, ensure_ascii=False, indent=1, default=str)
    print(f"\nflagged {flagged} of {len(out)}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
