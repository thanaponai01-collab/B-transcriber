"""Issue 302 probe: hotword boosting by CTC beam search (pyctcdecode) over the Thai wav2vec2 CTC model.

Prereg: transcribe/eval/prereg/ctc-hotwords-01.json. Window: the 15-min F1 glossary window
(output/timeline_listen/glossary/win.wav) cut into the production cues of base.db (no glossary).

    python tools/ctc_hotwords.py emit  --ckpt models/wav2vec2-th-ctc.pt --out E.npz   # GPU, once per checkpoint
    python tools/ctc_hotwords.py gate  E.npz                                           # word-delimiter rate
    python tools/ctc_hotwords.py sweep E.npz --out R.json                              # CPU, every arm

pyctcdecode is not a project dependency: it pins numpy<2. Install it outside site-packages with
`pip install --no-deps --target DIR pyctcdecode==0.5.0 pygtrie` and put DIR on PYTHONPATH.
"""
from __future__ import annotations

import argparse
import difflib
import json
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
WIN = Path("output/timeline_listen/glossary")
# The 21-term list of docs/ENGINES.md "Name glossaries make the model invent speech" (run.py).
GLOSSARY = ["แม็กซ์", "เวอร์สแตปเปน", "รัสเซล", "นอริส", "แม็คลาเรน", "อัลไพน์", "เมอร์เซเดส", "เรดบูล",
            "เฟอร์รารี่", "แฮมิลตัน", "เลอแคลร์", "แอนโทเนลลี", "กาสลี่", "โคลาปินโต", "เซสชัน", "อินไซด์",
            "เอาท์ไซด์", "วิทยุ", "เวรกรรม", "MVP", "F1"]
PAD_MS = 250
WEIGHTS = (1.0, 2.0, 4.0, 8.0)
BEAMS = (20, 50, 100)


def cues(win_dir: Path) -> list[tuple[int, int, str]]:
    from transcribe.db import store
    conn = store.connect(win_dir / "base.db")
    job = max(j.id for j in store.list_jobs(conn))
    return [(t.start_ms, t.end_ms, t.text) for t in store.get_tokens(conn, job)]


def emit(ckpt: str, out: Path, win_dir: Path) -> None:
    import soundfile as sf
    import torch
    from transcribe.pipeline.word_align import ThaiCTCAligner
    audio, sr = sf.read(win_dir / "win.wav", dtype="float32")
    ctc = ThaiCTCAligner(audio, sr, model=ckpt)
    ctc.load()
    arrays, meta = {}, []
    for i, (s, e, text) in enumerate(cues(win_dir)):
        lo, hi = max(0, s - PAD_MS), min(len(audio) * 1000 // sr, e + PAD_MS)
        seg = audio[lo * sr // 1000:hi * sr // 1000]
        seg = (seg - seg.mean()) / np.sqrt(seg.var() + 1e-7)
        with torch.inference_mode():
            logits = ctc._model(torch.from_numpy(seg)[None].to("cuda").half())[0][0].float()
        arrays[f"c{i}"] = torch.log_softmax(logits, -1).cpu().numpy().astype(np.float16)
        meta.append({"start_ms": s, "end_ms": e, "whisper": text})
    ctc.unload()
    labels = [k for k, _ in sorted(ctc._vocab.items(), key=lambda kv: kv[1])]
    np.savez_compressed(out, meta=json.dumps({"ckpt": ckpt, "labels": labels, "blank": ctc._blank,
                                              "cues": meta}, ensure_ascii=False), **arrays)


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


def gate(path: Path) -> dict:
    meta, lps = load(path)
    texts = [greedy(meta, lp) for lp in lps]
    chars = sum(len(t.replace(" ", "")) for t in texts)
    spaces = sum(t.strip().count(" ") for t in texts)
    words = [w for t in texts for w in t.split()]
    hot = [g for g in GLOSSARY if all(ch in meta["labels"] for ch in g)]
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
    hot = [g for g in GLOSSARY if all(ch in meta["labels"] for ch in g)]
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


def main() -> None:
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    e = sub.add_parser("emit")
    e.add_argument("--ckpt", required=True)
    e.add_argument("--out", type=Path, required=True)
    e.add_argument("--win", type=Path, default=WIN)
    g = sub.add_parser("gate")
    g.add_argument("npz", type=Path)
    s = sub.add_parser("sweep")
    s.add_argument("npz", type=Path)
    s.add_argument("--out", type=Path, required=True)
    a = ap.parse_args()
    if a.cmd == "emit":
        emit(a.ckpt, a.out, a.win)
    elif a.cmd == "gate":
        print(json.dumps(gate(a.npz), ensure_ascii=False, indent=1))
    else:
        sweep(a.npz, a.out)


if __name__ == "__main__":
    main()
