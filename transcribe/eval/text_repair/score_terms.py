"""Apply edits to the baseline term-recall hypotheses and score. Usage: score_terms.py edits.json out.json [kind]"""
import json, sys
from pathlib import Path
from transcribe.eval import term_recall as tr

here = Path(__file__).parent
base = json.loads((here / "baseline.json").read_text(encoding="utf-8"))
edits = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
kind = sys.argv[3] if len(sys.argv) > 3 else None
termset = json.loads(tr.TERMSET.read_text(encoding="utf-8"))
hyps = {it["id"]: it["hyp"] for it in base["items"]}
applied = missed = 0
for e in edits:
    if e["id"] not in hyps or (kind and e["kind"] != kind):
        continue
    if e["find"] in hyps[e["id"]]:
        hyps[e["id"]] = hyps[e["id"]].replace(e["find"], e["replace"], 1); applied += 1
    else:
        missed += 1
rows = tr.score_rows(termset, hyps)
bias_keys = [tr._key(t) for t in tr.read_bias_terms(tr.BIAS_TERMS)]
new = {"label": f"text repair {kind or 'all'}", "items": rows, "summary": tr.summarize(rows, bias_keys)}
Path(sys.argv[2]).write_text(json.dumps(new, ensure_ascii=False, indent=1), encoding="utf-8")
print("edits applied", applied, "missed", missed)
for name, s in new["summary"].items():
    print(name, "latin", s["latin"], f"{s['latin_hits']}/{s['terms']}", s.get("latin_ci"), "any", s["any"], "spurious", s["spurious"])
print({f: tr.paired(base, new, f) for f in ("latin", "any")})
