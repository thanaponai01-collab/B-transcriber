"""Compare two mutants.py runs across a move: a mutant is keyed by its function's name, its kind and
its place among that function's sites of that kind, not by file and line.

    python tools/mutant_keys.py BASE_ROOT BASE_CONTEXTS BASE_KILLS CAND_ROOT CAND_CONTEXTS CAND_KILLS
"""
import ast, collections, json, sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "debloat"))
from mutants import sites  # noqa: E402


def keys(root: Path, contexts: Path, kills: Path) -> dict:
    ctx = json.load(open(contexts, encoding="utf-8"))["files"]
    run = json.load(open(kills, encoding="utf-8"))
    by_file = collections.defaultdict(dict)
    for m in run["mutants"]:
        src, line, kind, i = m["id"].rsplit(":", 3)
        by_file[src][int(i)] = bool(m["killed_by"])
    out = {}
    for src, killed in by_file.items():
        rec = ctx.get(src) or ctx.get(src.replace("/", "\\"))
        covered = {q for q, fn in rec.get("functions", {}).items()
                   if any(rec["contexts"].get(str(n)) for n in fn.get("executed_lines", []))}
        tree = ast.parse((root / src).read_text(encoding="utf-8"))
        seen = collections.Counter()
        for i, (node, qual) in enumerate(sites(tree, covered)):
            k = (qual.split(".")[0], type(node).__name__)
            seen[k] += 1
            if i in killed:
                out[f"{k[0]}:{k[1]}:{seen[k]}"] = killed[i]
    return out


def main():
    a = keys(Path(sys.argv[1]), Path(sys.argv[2]), Path(sys.argv[3]))
    b = keys(Path(sys.argv[4]), Path(sys.argv[5]), Path(sys.argv[6]))
    both = set(a) & set(b)
    lost = sorted(k for k in both if a[k] and not b[k])
    gained = sorted(k for k in both if b[k] and not a[k])
    only_a, only_b = sorted(set(a) - set(b)), sorted(set(b) - set(a))
    funcs = lambda ks: sorted({k.split(":")[0] for k in ks})  # noqa: E731
    print(json.dumps({
        "base": {"mutants": len(a), "killed": sum(a.values())}, "cand": {"mutants": len(b), "killed": sum(b.values())},
        "same_key": len(both), "killed_in_base_not_cand": lost, "killed_in_cand_not_base": gained,
        "only_base": {"n": len(only_a), "killed": sum(a[k] for k in only_a), "functions": funcs(only_a)},
        "only_cand": {"n": len(only_b), "killed": sum(b[k] for k in only_b),
                      "survived": sorted(k for k in only_b if not b[k]), "functions": funcs(only_b)}}, indent=1))


if __name__ == "__main__":
    main()
