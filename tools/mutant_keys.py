"""Compare two mutants.py runs across code that moved: each mutant is placed in its top-level
function by its line, so a function compares wherever it lives.

    python tools/mutant_keys.py BASE_ROOT BASE_KILLS CAND_ROOT CAND_KILLS

A function whose source text is the same on both sides must have the same kills, mutant by
mutant; one that differs is listed (rerun those mutants before calling it a change: a test that
hangs under load counts as a kill). A changed or moved function is compared by its counts.
"""
import ast, json, sys
from pathlib import Path


def by_function(root: Path, kills: Path) -> dict:
    run = json.load(open(kills, encoding="utf-8"))
    defs, kinds, out = {}, {}, {}
    for m in sorted(run["mutants"], key=lambda m: (m["id"].rsplit(":", 3)[0], int(m["id"].rsplit(":", 1)[1]))):
        src, line, kind, _ = m["id"].rsplit(":", 3)
        if src not in defs:
            text = (root / src).read_text(encoding="utf-8")
            tree = ast.parse(text)
            kinds[src] = {(n.lineno, type(n).__name__) for n in ast.walk(tree) if hasattr(n, "lineno")}
            defs[src] = [(n.lineno, n.end_lineno, n.name, ast.get_source_segment(text, n)) for n in tree.body
                         if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))]
        if (int(line), kind) not in kinds[src]:
            sys.exit(f"{m['id']}: no {kind} on that line of {root / src}; is the tree at the commit the run used?")
        name, text = next(((n, t) for a, b, n, t in defs[src] if a <= int(line) <= b), ("<module>", ""))
        out.setdefault((name, text), []).append((m["id"], kind, bool(m["killed_by"])))
    return out


def main():
    a = by_function(Path(sys.argv[1]), Path(sys.argv[2]))
    b = by_function(Path(sys.argv[3]), Path(sys.argv[4]))
    same, differ, changed = 0, [], {}
    for key in sorted(set(a) | set(b)):
        if key in a and key in b and key[1]:
            if [x[1] for x in a[key]] != [y[1] for y in b[key]]:
                sys.exit(f"{key[0]}: same text, different mutants; the two runs covered it differently")
            pairs = [(x[0], y[0]) for x, y in zip(a[key], b[key]) if x[1:] != y[1:]]
            same += not pairs
            differ += [{"function": key[0], "base": x, "cand": y} for x, y in pairs]
            continue
        row = changed.setdefault(key[0], {"function": key[0], "base": [0, 0], "cand": [0, 0]})
        for side, d in (("base", a), ("cand", b)):
            row[side][0] += len(d.get(key, []))
            row[side][1] += sum(k for *_, k in d.get(key, []))
    changed = list(changed.values())
    total = lambda d: [sum(len(v) for v in d.values()), sum(k for v in d.values() for *_, k in v)]  # noqa: E731
    print(json.dumps({"base": total(a), "cand": total(b), "same_text_same_kills": same,
                      "same_text_kills_differ": differ, "changed": changed}, indent=1))


if __name__ == "__main__":
    main()
