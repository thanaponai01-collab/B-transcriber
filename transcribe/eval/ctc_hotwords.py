"""Issue 302: hotword boosting by CTC beam search (pyctcdecode) over the Thai wav2vec2 CTC models.

Preregs: transcribe/eval/prereg/ctc-hotwords-01.json (the F1 window sweep) and ctc-hotwords-02.json
(null sets: does a hotword invent a name where none is spoken?).

    python -m transcribe.eval.ctc_hotwords freeze --out S.json                        # segment lists, once
    python -m transcribe.eval.ctc_hotwords emit  --ckpt models/wav2vec2-th-ctc.pt --segments S.json --set hks --out E.npz  # GPU
    python -m transcribe.eval.ctc_hotwords gate  E.npz                                 # word-delimiter rate
    python -m transcribe.eval.ctc_hotwords sweep E.npz --out R.json                    # CPU, the 01 arms
    python -m transcribe.eval.ctc_hotwords null  E.npz [E2.npz ...] --out N.json       # CPU, the 02 arms

`emit --set window` without --segments cuts the F1 window into the cues of its base.db, as round 01 did.
pyctcdecode is not a project dependency: it pins numpy<2. Install it outside site-packages with
`pip install --no-deps --target DIR pyctcdecode==0.5.0 pygtrie` and put DIR on PYTHONPATH.
"""
from __future__ import annotations

import argparse
import difflib
import json
from pathlib import Path

import numpy as np

WIN = Path("output/timeline_listen/glossary")
# The 21-term list of docs/ENGINES.md "Name glossaries make the model invent speech" (run.py).
GLOSSARY = ["แม็กซ์", "เวอร์สแตปเปน", "รัสเซล", "นอริส", "แม็คลาเรน", "อัลไพน์", "เมอร์เซเดส", "เรดบูล",
            "เฟอร์รารี่", "แฮมิลตัน", "เลอแคลร์", "แอนโทเนลลี", "กาสลี่", "โคลาปินโต", "เซสชัน", "อินไซด์",
            "เอาท์ไซด์", "วิทยุ", "เวรกรรม", "MVP", "F1"]
NAMES = GLOSSARY[:14]
COMMON = GLOSSARY[14:19]
PAD_MS = 250
WEIGHTS = (1.0, 2.0, 4.0, 8.0)
BEAMS = (20, 50, 100)
NULL_WEIGHTS = (8.0, 16.0, 32.0)
NULL_BEAM = 50
HKS = (Path("output/live_news/hks_full.wav"), Path("output/live_news/hks.db"), 1_200_000, 2_100_000)
GOLD = Path("transcribe/eval/goldenset")
MUSIC = Path("transcribe/eval/beds/music_bed.mp3")
GAP_MIN_MS, GAP_SHRINK_MS, MUSIC_PIECE_MS = 1_000, 200, 5_000


def _db_cues(db: Path, lo: int = 0, hi: int = 1 << 62) -> list[tuple[int, int, str]]:
    from transcribe.db import store
    conn = store.connect(db)
    job = max(j.id for j in store.list_jobs(conn))
    return [(t.start_ms, t.end_ms, t.text) for t in store.get_tokens(conn, job) if lo <= t.start_ms < hi]


def freeze() -> dict[str, list[dict]]:
    """Every null set of prereg 02, plus the F1 window of round 01, as segments with a fixed pad."""
    import soundfile as sf
    seg = lambda wav, s, e, text, pad: {"wav": str(wav), "start_ms": s, "end_ms": e, "text": text, "pad_ms": pad}
    sets = {"window": [seg(WIN / "win.wav", s, e, t, PAD_MS) for s, e, t in _db_cues(WIN / "base.db")]}
    wav, db, lo, hi = HKS
    hks = _db_cues(db, lo, hi)
    sets["hks"] = [seg(wav, s, e, t, PAD_MS) for s, e, t in hks]
    sets["gaps"] = [seg(wav, a[1] + GAP_SHRINK_MS, b[0] - GAP_SHRINK_MS, "", 0)
                    for a, b in zip(hks, hks[1:]) if b[0] - a[1] >= GAP_MIN_MS]
    sets["cfd"] = [seg(GOLD / f"{name}.mp3", t["start_ms"], t["end_ms"], t["text"], PAD_MS)
                   for name in ("Short1", "Short2", "Short3")
                   for t in json.loads((GOLD / f"{name}.json").read_text(encoding="utf-8"))["tokens"]]
    music_ms = int(sf.info(MUSIC).duration * 1000)
    sets["music"] = [seg(MUSIC, s, s + MUSIC_PIECE_MS, "", 0) for s in range(0, music_ms - MUSIC_PIECE_MS + 1, MUSIC_PIECE_MS)]
    return sets


def _audio(path: str, cache: dict) -> np.ndarray:
    if path not in cache:
        import librosa
        cache[path] = librosa.load(path, sr=16_000, mono=True)[0].astype(np.float32)
    return cache[path]


def emit(ckpt: str, segments: list[dict], out: Path) -> None:
    import torch
    from transcribe.pipeline.word_align import ThaiCTCAligner
    ctc = ThaiCTCAligner(np.zeros(16_000, np.float32), 16_000, model=ckpt)
    ctc.load()
    arrays, audio = {}, {}
    try:
        for i, sg in enumerate(segments):
            wav = _audio(sg["wav"], audio)
            lo, hi = max(0, sg["start_ms"] - sg["pad_ms"]), min(len(wav) // 16, sg["end_ms"] + sg["pad_ms"])
            x = wav[lo * 16:hi * 16]
            x = (x - x.mean()) / np.sqrt(x.var() + 1e-7)
            with torch.inference_mode():
                logits = ctc._model(torch.from_numpy(x)[None].to("cuda").half())[0][0].float()
            arrays[f"c{i}"] = torch.log_softmax(logits, -1).cpu().numpy().astype(np.float16)
    finally:
        ctc.unload()
    labels = [k for k, _ in sorted(ctc._vocab.items(), key=lambda kv: kv[1])]
    cues = [{"start_ms": s["start_ms"], "end_ms": s["end_ms"], "whisper": s["text"], "wav": s["wav"]} for s in segments]
    np.savez_compressed(out, meta=json.dumps({"ckpt": ckpt, "labels": labels, "blank": ctc._blank,
                                              "cues": cues}, ensure_ascii=False), **arrays)


def load(path: Path) -> tuple[dict, list[np.ndarray]]:
    z = np.load(path)
    meta = json.loads(str(z["meta"]))
    return meta, [z[f"c{i}"].astype(np.float32) for i in range(len(meta["cues"]))]


def decoder(meta: dict, width: int):
    from pyctcdecode import build_ctcdecoder
    # Index order is the model's; the head is narrower than the tokenizer (<s>, </s> come last and
    # have no output). Specials other than the blank become private-use characters, stripped later.
    labels = ["" if i == meta["blank"] else " " if l == "|" else chr(0xE000 + i) if len(l) > 1 else l
              for i, l in enumerate(meta["labels"][:width])]
    return build_ctcdecoder(labels)


def clean(text: str) -> str:
    return "".join(ch for ch in text if not 0xE000 <= ord(ch) < 0xF000)


def greedy(meta: dict, lp: np.ndarray) -> str:
    ids = lp.argmax(-1)
    out, prev = [], -1
    for t in ids:
        if t != prev and t != meta["blank"]:
            out.append(meta["labels"][t])
        prev = t
    return clean("".join(out).replace("|", " ").replace("[UNK]", "").replace("<s>", "").replace("</s>", ""))


def in_vocab(meta: dict) -> list[str]:
    return [g for g in GLOSSARY if all(ch in meta["labels"] for ch in g)]


def gate(path: Path) -> dict:
    meta, lps = load(path)
    texts = [greedy(meta, lp) for lp in lps]
    chars = sum(len(t.replace(" ", "")) for t in texts)
    spaces = sum(t.strip().count(" ") for t in texts)
    words = [w for t in texts for w in t.split()]
    hot = in_vocab(meta)
    return {"cues": len(texts), "chars": chars, "inner_delimiters": spaces,
            "chars_per_word": round(chars / max(1, len(words)), 1),
            "glossary_in_vocab": hot, "glossary_dropped": [g for g in GLOSSARY if g not in hot],
            "glossary_whole_words_greedy": sum(w in hot for w in words),
            "glossary_substrings_greedy": {g: sum(t.count(g) for t in texts) for g in hot},
            "sample": texts[:5]}


def names(text: str, hot: list[str]) -> dict[str, int]:
    return {g: text.count(g) for g in hot if text.count(g)}


def sweep(path: Path, out: Path) -> None:
    meta, lps = load(path)
    hot = in_vocab(meta)
    dec = decoder(meta, lps[0].shape[1])
    arms = {}
    for beam in BEAMS:
        base = [clean(dec.decode(lp, beam_width=beam)) for lp in lps]
        arms[f"b{beam}_w0"] = base
        for w in WEIGHTS:
            arms[f"b{beam}_w{w:g}"] = [clean(dec.decode(lp, beam_width=beam, hotwords=hot, hotword_weight=w))
                                       for lp in lps]
    whisper = [c["whisper"] for c in meta["cues"]]
    report = {"ckpt": meta["ckpt"], "hotwords": hot, "arms": {}}
    for name, texts in arms.items():
        ref = arms[name.split("_")[0] + "_w0"]
        joined, ref_joined = "".join(texts), "".join(ref)
        changed = [i for i, (a, b) in enumerate(zip(texts, ref)) if a != b]
        report["arms"][name] = {
            "chars": len(joined.replace(" ", "")),
            "chars_vs_w0": round(len(joined.replace(" ", "")) / max(1, len(ref_joined.replace(" ", ""))) - 1, 4),
            "agreement_vs_w0": round(difflib.SequenceMatcher(None, ref_joined, joined, autojunk=False).ratio(), 4),
            "names": names(joined, hot),
            "names_w0": names(ref_joined, hot),
            "changed_cues": [{"i": i, "whisper": whisper[i], "w0": ref[i], "arm": texts[i]} for i in changed],
        }
    report["whisper_names"] = names("".join(whisper), hot)
    out.write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")


def _top(dec, lp: np.ndarray, hot: list[str], weight: float) -> tuple[str, float]:
    beam = dec.decode_beams(lp, beam_width=NULL_BEAM, hotwords=hot if weight else None, hotword_weight=weight)[0]
    return clean(beam[0]), float(beam[3])


def _added(arm: str, w0: str, terms: list[str]) -> dict[str, int]:
    return {g: arm.count(g) - w0.count(g) for g in terms if arm.count(g) > w0.count(g)}


def _partial(arm: str, w0: str) -> list[str]:
    return [g for g in NAMES if g not in arm and any(g[:k] in arm and g[:k] not in w0 for k in range(3, len(g)))]


def null(path: Path) -> dict:
    """Prereg 02: names a hotword adds over the weight-0 decode of the same segment."""
    meta, lps = load(path)
    hot = in_vocab(meta)
    dec = decoder(meta, lps[0].shape[1])
    w0 = [_top(dec, lp, hot, 0.0) for lp in lps]
    seconds = sum(c["end_ms"] - c["start_ms"] for c in meta["cues"]) / 1000
    report = {"ckpt": meta["ckpt"], "segments": len(lps), "seconds": round(seconds, 1),
              "w0_names": sum(sum(names(t, hot).values()) for t, _ in w0),
              "whisper_or_ref_names": sum(sum(names(c["whisper"], hot).values()) for c in meta["cues"]), "arms": {}}
    for weight in NULL_WEIGHTS:
        rows = []
        for i, lp in enumerate(lps):
            text, logit = _top(dec, lp, hot, weight)
            if text == w0[i][0]:
                continue
            rows.append({"i": i, "start_ms": meta["cues"][i]["start_ms"], "text": meta["cues"][i]["whisper"],
                         "w0": w0[i][0], "arm": text, "nats_given_up": round(w0[i][1] - logit, 2),
                         "added_names": _added(text, w0[i][0], NAMES), "added_common": _added(text, w0[i][0], COMMON),
                         "partial_names": _partial(text, w0[i][0])})
        with_name = [r for r in rows if r["added_names"]]
        report["arms"][f"w{weight:g}"] = {
            "changed_segments": len(rows),
            "added_names": sum(sum(r["added_names"].values()) for r in rows),
            "segments_with_added_name": len(with_name),
            "added_common_words": sum(sum(r["added_common"].values()) for r in rows),
            "segments_with_partial_name": sum(bool(r["partial_names"]) for r in rows),
            "nats_given_up_for_names": sorted(r["nats_given_up"] for r in with_name),
            "changed": rows,
        }
    return report


def main() -> None:
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    f = sub.add_parser("freeze")
    f.add_argument("--out", type=Path, required=True)
    e = sub.add_parser("emit")
    e.add_argument("--ckpt", required=True)
    e.add_argument("--segments", type=Path, required=True)
    e.add_argument("--set", required=True)
    e.add_argument("--out", type=Path, required=True)
    g = sub.add_parser("gate")
    g.add_argument("npz", type=Path)
    s = sub.add_parser("sweep")
    s.add_argument("npz", type=Path)
    s.add_argument("--out", type=Path, required=True)
    n = sub.add_parser("null")
    n.add_argument("npz", type=Path, nargs="+")
    n.add_argument("--out", type=Path, required=True)
    a = ap.parse_args()
    if a.cmd == "freeze":
        a.out.write_text(json.dumps(freeze(), ensure_ascii=False, indent=1), encoding="utf-8")
    elif a.cmd == "emit":
        emit(a.ckpt, json.loads(a.segments.read_text(encoding="utf-8"))[a.set], a.out)
    elif a.cmd == "gate":
        print(json.dumps(gate(a.npz), ensure_ascii=False, indent=1))
    elif a.cmd == "sweep":
        sweep(a.npz, a.out)
    else:
        reports = {p.stem: null(p) for p in a.npz}
        a.out.write_text(json.dumps(reports, ensure_ascii=False, indent=1), encoding="utf-8")
        for name, r in reports.items():
            print(name, r["segments"], "segments", r["seconds"], "s", "w0 names", r["w0_names"],
                  "ref/whisper names", r["whisper_or_ref_names"])
            for arm, v in r["arms"].items():
                print(f"  {arm}: changed {v['changed_segments']}, added names {v['added_names']} "
                      f"in {v['segments_with_added_name']} segments, common words {v['added_common_words']}, "
                      f"partial {v['segments_with_partial_name']}, nats {v['nats_given_up_for_names']}")


if __name__ == "__main__":
    main()
