---
name: ctc-aligner-model
status: failed
updated: 2026-12-03
---

# Does a CTC model that hears Thai better place word_align's word edges better?

## What we know

Not so far. word_align force-aligns Whisper's text on the CTC model, then the T5 snaps move starts
and ends onto the sound, so the CTC mostly decides where the snaps look. A model with much better
Thai recognition (Dolphin small, CER 0.19-0.21 vs sakares 0.48 on the CFD gold cues) scores the same
on the timing judge's tune split (67.9% → 67.5% within one frame, CI −3.0…+2.6). Its 40 ms output
frames are twice as coarse as sakares' 20 ms. The judge's reference is agent marks (rank 3), not the
user's (`file:.owner/memory/timing-references.md`).

## Tried

| Date | Tried | Result | Verdict | Evidence |
|---|---|---|---|---|
| 2026-11-28 | T2: airesearch wav2vec2 checkpoint | tune +3.3 (CI +0.4…+6.5, 22/19), heldout +0.4 (CI −2.1…+3.0) | weak; config still sakares | `file:transcribe/eval/judge/TRIALS.md` |
| 2026-12-03 | T13: Dolphin small CTC (sherpa-onnx int8, BPE, 40 ms) through a DolphinCTCAligner, own kaldi fbank (CER 0.211 vs sherpa's 0.198) | tune w1 67.9 → 67.5 (30 better / 24 worse); starts 72.6 → 73.3, ends 63.2 → 61.8; text identical | failed on tune, reverted; code in commit 9cc3c678 | `file:transcribe/eval/judge/prereg/dolphin-align-01.results.json` |

## Retry when

- The user's Praat marks exist (a rank-1 reference could move the verdict).
- A CTC model with ≤20 ms frames and Thai CER well under sakares appears; or the snaps are turned off and the CTC alone is judged (where hearing should matter most).
