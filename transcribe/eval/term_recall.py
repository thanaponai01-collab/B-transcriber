"""English F1 term recall: does Engine A keep the English terms the speaker said?

`cer_thai` cannot see a dropped or Thai-misheard English term (the 4-clip gold set has 26 Latin
words), so this eval counts terms directly. A term is a run of Latin words in a reference cue of
`termset/f1_terms.json` (owner-corrected Engine A cues from 1RaceClub footage plus the Singapore gold
clip). Per term occurrence:
  latin  the term is in the hypothesis in Latin script (primary; owner's script policy 2026-11-28)
  any    in Latin or as a correct Thai-script spelling from the termset's `aliases` (secondary)
`spurious` counts hypothesis Latin runs matching no reference term, to catch a prompt that makes the
decoder invent English. This is a separate eval: it does not gate and is not in EvalMetrics.

    python -m transcribe.eval.term_recall score                      # production hyps, no GPU
    python -m transcribe.eval.term_recall run --out A.json [--set KEY=VALUE ...] [--bias-terms FILE]
    python -m transcribe.eval.term_recall compare A.json B.json       # paired bootstrap B - A

`run` ingests each source file whole as production does, decodes only the ingest speech spans that
overlap a cue (passed to the engine as its decode spans, so the decode windows match a whole-file
run), and scores the words overlapping the cue span +/- 250 ms. `language: auto` is picked per file on
the whole file, as production picks it. Coverage-guard gap re-decodes are not run.
"""
from __future__ import annotations

import argparse
import json
import random
import re
from pathlib import Path

_HERE = Path(__file__).resolve().parent
TERMSET = _HERE / "termset" / "f1_terms.json"
BIAS_TERMS = _HERE / "termset" / "f1_bias_terms.txt"
_ROOT = _HERE.parents[1]
_LATIN = re.compile(r"[A-Za-z]+(?:[ \-][A-Za-z]+)*")
MARGIN_MS, TOL_MS = 1_000, 250


def _key(text: str) -> str:
    return re.sub(r"[\s\-]", "", text).lower()


def terms_of(ref: str) -> list[str]:
    return [_key(t) for t in _LATIN.findall(ref)]


def score_item(ref: str, hyp: str, termset: dict) -> dict:
    """Match each reference term once against the hypothesis, longest term first."""
    terms = sorted(terms_of(ref), key=len, reverse=True)
    runs = [_key(r) for r in _LATIN.findall(hyp)]
    thai = re.sub(r"\s", "", hyp)
    variants, aliases, thai_ok = termset["latin_variants"], termset["aliases"], set(termset["thai_ok"])

    def take_latin(term: str) -> bool:
        for form in [term, *variants.get(term, [])]:
            for i, run in enumerate(runs):
                if form in run:
                    runs[i] = run.replace(form, "#", 1)
                    return True
        return False

    def take_thai(term: str) -> bool:
        nonlocal thai
        for alias in sorted(aliases.get(term, []), key=len, reverse=True):
            if alias in thai:
                thai = thai.replace(alias, "#", 1)
                return True
        return False

    latin, anys = [], []
    for term in terms:
        hit = take_latin(term)
        thai_hit = not hit and take_thai(term)
        latin.append(hit or (thai_hit and term in thai_ok))
        anys.append(hit or thai_hit)
    spurious = sum(1 for run in runs if re.search(r"[a-z]{2,}", run))
    return {"terms": terms, "latin": latin, "any": anys, "spurious": spurious}


def in_list(term: str, bias_keys: list[str]) -> bool:
    return any(term in b or b in term for b in bias_keys)


def read_bias_terms(path: Path) -> list[str]:
    lines = path.read_text(encoding="utf-8").splitlines()
    return [ln.strip() for ln in lines if ln.strip() and not ln.startswith("#")]


def _rate(rows: list[dict], field: str, keep=lambda term: True) -> tuple[int, int]:
    pairs = [(hit, t) for r in rows for t, hit in zip(r["terms"], r[field]) if keep(t)]
    return sum(h for h, _ in pairs), len(pairs)


def _ci(rows: list[dict], field: str, n: int = 2000, seed: int = 0) -> tuple[float, float]:
    rows = [r for r in rows if r["terms"]]
    rng, vals = random.Random(seed), []
    for _ in range(n):
        hits, total = _rate([rng.choice(rows) for _ in rows], field)
        vals.append(hits / total)
    vals.sort()
    return round(vals[int(0.025 * n)], 4), round(vals[int(0.975 * n) - 1], 4)


def summarize(rows: list[dict], bias_keys: list[str]) -> dict:
    out = {}
    for name, subset in (("all", rows), ("purity", [r for r in rows if r["id"].startswith("purity")]),
                         ("singapore", [r for r in rows if r["id"].startswith("singapore")])):
        s = {"items_with_terms": sum(1 for r in subset if r["terms"]), "spurious": sum(r["spurious"] for r in subset)}
        for field in ("latin", "any"):
            hits, total = _rate(subset, field)
            s[field] = round(hits / total, 4) if total else None
            s[f"{field}_hits"], s["terms"] = hits, total
            if total:
                s[f"{field}_ci"] = _ci(subset, field)
        for label, keep in (("in_bias_list", lambda t: in_list(t, bias_keys)),
                            ("not_in_bias_list", lambda t: not in_list(t, bias_keys))):
            hits, total = _rate(subset, "latin", keep)
            s[f"latin_{label}"] = f"{hits}/{total}"
        out[name] = s
    return out


def score_rows(termset: dict, hyps: dict[str, str]) -> list[dict]:
    return [{"id": it["id"], "hyp": hyps[it["id"]], **score_item(it["ref"], hyps[it["id"]], termset)}
            for it in termset["items"] if it["id"] in hyps]


def _source_path(source: str) -> Path:
    if source.startswith("goldenset:"):
        return _HERE / "goldenset" / source.split(":", 1)[1]
    return Path(source)


def windows(items: list[dict], spans: list[tuple[int, int]]) -> list[tuple[int, int, list[tuple[int, int]]]]:
    """Decode windows for one source: the ingest speech spans overlapping each cue, merged, +/- MARGIN_MS.

    Each window carries its spans so the engine cuts exactly the decode windows production cuts."""
    chosen = sorted({sp for it in items for sp in spans if sp[1] > it["start_ms"] and sp[0] < it["end_ms"]})
    out: list[list] = []
    for sp in chosen:
        if out and sp[0] - MARGIN_MS <= out[-1][1]:
            out[-1][1] = max(out[-1][1], sp[1] + MARGIN_MS)
            out[-1][2].append(sp)
        else:
            out.append([max(0, sp[0] - MARGIN_MS), sp[1] + MARGIN_MS, [sp]])
    return [(lo, hi, sps) for lo, hi, sps in out]


def _ingest(source: Path, config: dict):
    """Production's whole-file ingest: (engine audio, speech spans in ms)."""
    from transcribe.pipeline import plan, run
    res = run._ingest_for_plan(str(source), config, plan.make_plan(config, None))
    return res.audio, [(s.start_ms, s.end_ms) for s in res.spans if s.kind == "speech"]


def decode(termset: dict, config: dict, bias_terms: list[str]) -> dict[str, str]:
    """Engine A over the production decode windows around every cue; the hypothesis text per item."""
    from transcribe.contracts import EngineInput
    from transcribe.pipeline import engine_run
    by_source: dict[str, list[dict]] = {}
    for it in termset["items"]:
        by_source.setdefault(it["source"], []).append(it)
    engine = engine_run.build_engine(config["engine_a"], config.get("device", "cuda"), config)
    engine.load()
    words: dict[str, list[tuple[int, int, str]]] = {}
    language = config.get("language") or "th"
    try:
        for source, items in by_source.items():
            audio, spans = _ingest(_source_path(source), config)
            lang = language
            if language == "auto" and hasattr(engine, "_pick_language"):
                engine._auto_language = None
                lang = engine._pick_language(audio)  # production picks once per file, on the whole file
            for lo, hi, sps in windows(items, spans):
                excerpt = audio[lo * 16:hi * 16]
                local = (tuple((a - lo, b - lo) for a, b in sps)
                         if config.get("decode_on_ingest_spans", True) else ())
                res = engine.transcribe(EngineInput(audio=excerpt, bias_terms=bias_terms,
                                                    language_hint=lang, speech_spans=local))
                got = res.raw.get("words") or [{"text": t.text, "start_ms": t.start_ms, "end_ms": t.end_ms}
                                               for t in res.tokens]
                words.setdefault(source, []).extend((w["start_ms"] + lo, w["end_ms"] + lo, w["text"]) for w in got)
    finally:
        engine.unload()
        engine_run._free_vram()
    return {it["id"]: " ".join(t.strip() for s, e, t in words.get(it["source"], [])
                               if e > it["start_ms"] - TOL_MS and s < it["end_ms"] + TOL_MS)
            for it in termset["items"]}


def reproduction(termset: dict, hyps: dict[str, str]) -> dict:
    """How often a windowed decode gives the production whole-file cue text, exactly and per term."""
    prod = {it["id"]: it["production_hyp"] for it in termset["items"] if "production_hyp" in it}
    same = sum(re.sub(r"\s", "", hyps[i]) == re.sub(r"\s", "", h) for i, h in prod.items())
    agree = total = 0
    for it in termset["items"]:
        if it["id"] in prod:
            a = score_item(it["ref"], prod[it["id"]], termset)["latin"]
            b = score_item(it["ref"], hyps[it["id"]], termset)["latin"]
            agree += sum(x == y for x, y in zip(a, b))
            total += len(a)
    return {"exact_text": f"{same}/{len(prod)}", "latin_term_agreement": f"{agree}/{total}"}


def paired(a: dict, b: dict, field: str, n: int = 2000, seed: int = 0) -> dict:
    ra = {r["id"]: r for r in a["items"]}
    rows = [(ra[r["id"]], r) for r in b["items"] if r["id"] in ra and r["terms"]]
    def delta(sample):
        ha, ta = _rate([x for x, _ in sample], field)
        hb, tb = _rate([y for _, y in sample], field)
        return hb / tb - ha / ta
    rng = random.Random(seed)
    vals = sorted(delta([rng.choice(rows) for _ in rows]) for _ in range(n))
    return {"delta": round(delta(rows), 4), "ci": (round(vals[int(0.025 * n)], 4), round(vals[int(0.975 * n) - 1], 4))}


def _config(overrides: list[str]) -> dict:
    import yaml
    cfg = yaml.safe_load((_ROOT / "transcribe" / "config.yaml").read_text(encoding="utf-8"))
    for override in overrides:
        dotted, _, raw = override.partition("=")
        *parents, leaf = dotted.split(".")
        node = cfg
        for part in parents:
            node = node.setdefault(part, {})
        node[leaf] = yaml.safe_load(raw)
    return cfg


def main() -> None:
    p = argparse.ArgumentParser()
    sub = p.add_subparsers(dest="cmd", required=True)
    sc = sub.add_parser("score")
    sc.add_argument("--out")
    r = sub.add_parser("run")
    r.add_argument("--out", required=True)
    r.add_argument("--set", action="append", default=[], metavar="KEY=VALUE")
    r.add_argument("--bias-terms", help="one term per line; default: no bias terms (production)")
    c = sub.add_parser("compare")
    c.add_argument("base")
    c.add_argument("new")
    args = p.parse_args()

    termset = json.loads(TERMSET.read_text(encoding="utf-8"))
    bias_keys = [_key(t) for t in read_bias_terms(BIAS_TERMS)]
    if args.cmd == "compare":
        a, b = (json.loads(Path(x).read_text(encoding="utf-8")) for x in (args.base, args.new))
        print(json.dumps({f: paired(a, b, f) for f in ("latin", "any")}, indent=1))
        print("spurious", sum(x["spurious"] for x in a["items"]), "->", sum(x["spurious"] for x in b["items"]))
        return
    if args.cmd == "score":
        hyps = {it["id"]: it["production_hyp"] for it in termset["items"] if "production_hyp" in it}
        result = {"label": "production whole-file hyps", "items": score_rows(termset, hyps)}
    else:
        bias = read_bias_terms(Path(args.bias_terms)) if args.bias_terms else []
        hyps = decode(termset, _config(args.set), bias)
        result = {"label": " ".join(args.set) or "current config", "bias_terms": args.bias_terms,
                  "reproduction": reproduction(termset, hyps), "items": score_rows(termset, hyps)}
    result["summary"] = summarize(result["items"], bias_keys)
    print(json.dumps({k: v for k, v in result.items() if k != "items"}, ensure_ascii=False, indent=1))
    if args.out:
        Path(args.out).parent.mkdir(parents=True, exist_ok=True)
        Path(args.out).write_text(json.dumps(result, ensure_ascii=False, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()
