"""Error buckets for one pass on TVSpeech, same taxonomy/alignment as the gold taxonomy (r0/text/scripts/taxonomy.py,
copied verbatim into tax_lib.py). Both sides: pythainlp.util.normalize, whitespace collapsed; ref has '[ns]' tags removed.
usage: buckets.py NAME [--field final]"""
import os
import sys, json, re, collections, argparse
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent)); sys.stdout.reconfigure(encoding="utf-8")
import tax_lib as T
from pythainlp.util import normalize
R2 = Path(os.environ.get("TVSPEECH_DIR", "output/tvspeech"))
ap = argparse.ArgumentParser(); ap.add_argument("name"); ap.add_argument("--field", default="final"); a = ap.parse_args()
meta = json.load(open(R2 / "out" / "meta.json", encoding="utf-8"))
hyp = {}
for l in open(R2 / "out" / f"{a.name}.jsonl", encoding="utf-8"):
    j = json.loads(l); hyp[j["audio_id"]] = j[a.field]
sp = lambda s: re.sub(r"\s+", " ", s).strip()
tot = collections.Counter(); N = E = 0; ex = collections.defaultdict(list)
for m in [x for x in meta if x["audio_id"] in hyp]:
    r = normalize(sp(re.sub(r"\[ns\]", " ", m["ref"]))); h = normalize(sp(hyp[m["audio_id"]]))
    ops = T.align(r, h); e = sum(o[0] != "eq" for o in ops); N += len(r); E += e
    for name, grp in T.bucket_ops(ops):
        tot[name] += len(grp)
        if len(ex[name]) < 4 and (name.endswith("run>=3") or name.startswith("latin") or name in ("numeral", "space")):
            ex[name].append((m["audio_id"], "".join(o[1] or "" for o in grp if o[0] != "ins") + " -> " + "".join(o[2] or "" for o in grp if o[0] != "del")))
print(f"{a.name}: ref chars {N}, edits {E} (all-char CER with spaces kept {E/N:.4f}); bucket sum {sum(tot.values())}")
for k in T.ORDER: print(f"   {k:22} {tot[k]:5d}  {tot[k]/E*100:5.1f}%")
for k, v in ex.items():
    for x in v: print(f"  eg {k}: {x}")
