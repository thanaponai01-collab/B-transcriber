"""Sort a run's Thai character errors by cause.

    python -m transcribe.eval.harness --experiment --dump-hyp out/hyp
    python -m transcribe.eval.errors out/hyp

Each reference/output pair is aligned exactly as `cer_thai` aligns it. Consecutive
deletions and insertions are grouped into runs, each placed in time from its cue, and
each deletion run is labelled by what the output holds over the same stretch:
`dropped` (no output cue at all: speech never decoded), `digits` (the output wrote a
number as digits), `latin` (the output wrote it in Latin letters), or `inside` (output Thai
is there but shorter: a word skipped inside a cue).
"""
from __future__ import annotations

import argparse
import json
import re
from collections import Counter
from pathlib import Path

import yaml

from transcribe.eval.metrics import _THAI_CHAR, _normalize_tokens

_GOLDENSET = Path(__file__).parent / "goldenset"


def _timed_thai(tokens: list[dict]) -> list[tuple[str, float, int]]:
    """(char, time in ms, cue index) for every Thai character, spread evenly over its cue."""
    out = []
    for n, t in enumerate(tokens):
        chars = [c for c in t["text"] if _THAI_CHAR.match(c)]
        span = max(0.0, float(t["end_ms"]) - float(t["start_ms"]))
        for i, c in enumerate(chars):
            out.append((c, float(t["start_ms"]) + span * (i + 0.5) / max(1, len(chars)), n))
    return out


def _runs(ops, side: str, chars):
    """Group editops of one kind whose source positions are consecutive within one cue."""
    runs: list[list[int]] = []
    for tag, i, j in ops:
        pos = i if side == "delete" else j
        if tag != side:
            continue
        if runs and pos == runs[-1][-1] + 1 and chars[pos][2] == chars[runs[-1][-1]][2]:
            runs[-1].append(pos)
        else:
            runs.append([pos])
    return runs


def _label(lo: float, hi: float, hyp_tokens: list[dict], pad_ms: float = 150.0) -> str:
    over = [t for t in hyp_tokens if t["start_ms"] < hi + pad_ms and t["end_ms"] > lo - pad_ms]
    if not over:
        return "dropped"
    text = " ".join(t["text"].lower() for t in over)
    if re.search(r"[a-z]", text):
        return "latin"
    if re.search(r"[0-9]", text):
        return "digits"
    return "inside"


def analyse(ref_tokens: list[dict], hyp_tokens: list[dict], config: dict) -> dict:
    from rapidfuzz.distance import Levenshtein
    ref_tokens = _normalize_tokens(ref_tokens, config)
    hyp_tokens = _normalize_tokens(hyp_tokens, config)
    ref = _timed_thai(ref_tokens)
    hyp = _timed_thai(hyp_tokens)
    ops = Levenshtein.editops("".join(c[0] for c in ref), "".join(c[0] for c in hyp))
    dele = Counter()
    runs = []
    for r in _runs(ops, "delete", ref):
        lo, hi = ref[r[0]][1], ref[r[-1]][1]
        label = _label(lo, hi, hyp_tokens)
        dele[label] += len(r)
        runs.append({"kind": "del", "label": label, "chars": len(r), "ms": [round(lo), round(hi)],
                     "text": "".join(ref[i][0] for i in r)})
    ins = Counter()
    for r in _runs(ops, "insert", hyp):
        lo, hi = hyp[r[0]][1], hyp[r[-1]][1]
        over_ref = [t for t in ref_tokens if t["start_ms"] < hi + 150 and t["end_ms"] > lo - 150]
        label = "extra" if not over_ref else "inside"
        ins[label] += len(r)
        runs.append({"kind": "ins", "label": label, "chars": len(r), "ms": [round(lo), round(hi)],
                     "text": "".join(hyp[i][0] for i in r)})
    sub = sum(1 for tag, _, _ in ops if tag == "replace")
    return {"ref_chars": len(ref), "sub": sub, "del": dict(dele), "ins": dict(ins),
            "del_by_size": _by_size([x for x in runs if x["kind"] == "del"]),
            "runs": sorted(runs, key=lambda x: -x["chars"])}


def _by_size(runs: list[dict]) -> dict:
    sizes = Counter()
    for r in runs:
        sizes["1-2" if r["chars"] <= 2 else "3-9" if r["chars"] < 10 else "10+"] += r["chars"]
    return dict(sizes)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("hyp_dir", help="directory written by harness --dump-hyp")
    ap.add_argument("--config", default="transcribe/config.yaml")
    ap.add_argument("--top", type=int, default=8, help="largest runs to print per clip")
    args = ap.parse_args()
    config = yaml.safe_load(Path(args.config).read_text(encoding="utf-8"))
    hyp_files = sorted(Path(args.hyp_dir).glob("*.json"))
    if not hyp_files:
        raise SystemExit(f"no <clip>.json files in {args.hyp_dir}; run harness --dump-hyp first")
    total = Counter()
    for hf in hyp_files:
        gold = _GOLDENSET / hf.name
        if not gold.exists():
            raise SystemExit(f"{hf.name}: no gold reference at {gold}")
        a = analyse(json.loads(gold.read_text(encoding="utf-8"))["tokens"],
                    json.loads(hf.read_text(encoding="utf-8"))["tokens"], config)
        total["ref"] += a["ref_chars"]
        total["sub"] += a["sub"]
        for k, v in a["del"].items():
            total["del:" + k] += v
        for k, v in a["ins"].items():
            total["ins:" + k] += v
        for k, v in a["del_by_size"].items():
            total["delsize:" + k] += v
        print(f"\n== {hf.stem}  ref={a['ref_chars']} sub={a['sub']} del={a['del']} ins={a['ins']}"
              f" del_by_run_size={a['del_by_size']}")
        for r in a["runs"][: args.top]:
            print(f"  {r['kind']} {r['label']:<8} {r['chars']:>3}  {r['ms'][0] / 1000:7.2f}-"
                  f"{r['ms'][1] / 1000:7.2f}s  {r['text']}")
    n = total.pop("ref") or 1
    print("\n== all clips (share of reference Thai chars)")
    for k in sorted(total):
        print(f"  {k:<16} {total[k]:>5}  {total[k] / n:.4f}")


if __name__ == "__main__":
    main()
