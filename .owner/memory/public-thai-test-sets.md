---
name: public-thai-test-sets
status: open
updated: 2026-12-01
---

# Can a public Thai test set judge engine changes that the 4-clip gold set cannot?

## What we know

TVSpeech (`typhoon-ai/TVSpeech`, 570 utterances, 18 YouTube videos, January 2026) is clean for the
incumbent and gives a text ruler with an MDE of 0.004 to 0.008 CER for a small change, against the gold
set's 0.029. Our scoring reproduces the paper's Typhoon large-v3 number (6.04% vs 6.32%), so numbers here
compare with the outside world. Rerun with `file:tools/tvspeech/` (see `file:transcribe/eval/PUBLIC_SETS.md`).
The incumbent scores 14.9%, and 46% of its edits are dropped runs of speech on this in-the-wild audio.
FLEURS-th is in the incumbent's training data; GigaSpeech2 and CommonVoice are in Typhoon's.

## Tried

| Date | Tried | Result | Verdict | Evidence |
|---|---|---|---|---|
| 2026-12-01 | Ingest VAD `vad_threshold` 0.35 → 0.20 / 0.10 / 0.02 on TVSpeech (spans checked to change) | tune 0.10 +0.0114 [+0.0025, +0.0172]; heldout +0.0019 [−0.0002, +0.0047], 6/9 better; deletion runs −3% on heldout; gold output identical | failed (a); VAD is a small share of the dropped speech | `file:transcribe/eval/PUBLIC_SETS.md` round 4, `output/loop-20261201/r6/` |
| 2026-12-01 | TVSpeech as a rank-2 ruler: A/A, MDE, reproduce a published number | A/A 0; MDE 0.004-0.008; Typhoon large-v3 6.04% vs published 6.32%; incumbent 0.149 [0.117, 0.181] | worked | `file:transcribe/eval/PUBLIC_SETS.md` round 1, `output/tvspeech/out/` |
| 2026-12-01 | Typhoon large-v3 as Engine A (re-probe on the TVSpeech evidence; gold, then FLEURS adverse, then HKS edge ruler) | Gold: no confirmed regression, every point estimate worse, English terms written in Thai script. FLEURS: +0.026 [+0.021, +0.031] worse, a numeral convention (ties without digits). TVSpeech without digits still 0.124 vs 0.062. 1.4x slower, VRAM 4.8 → 7.0 GB | failed | `file:transcribe/eval/PUBLIC_SETS.md` round 2 |
| 2026-12-01 | Engine VAD threshold 0.35 vs 0.20 / 0.10, picked on 9 TVSpeech tune videos | Both slightly worse (0.1379 → 0.1387 / 0.1384); deletion-run characters 4,089 in every arm. The knob was mostly inert: the engine windows on the ingest VAD spans (top-level `vad_threshold`), which were identical across arms | inconclusive (wrong knob) | `file:transcribe/eval/PUBLIC_SETS.md` round 3 |

## Retry when

- Dropped speech on TVSpeech: a fix aimed at decoder-side drops (segment filters, the hallucination filter on VAD silence, another engine). Done 2026-12-01: the ingest VAD alone gains at most about 0.011 on tune and failed heldout.

- Typhoon: its numerals and Latin terms are put into the project's conventions before scoring (so the
  comparison is on words), or the user's own material shows the incumbent dropping speech as on TVSpeech.
- GigaSpeech2 would add nothing clean for Typhoon (it is in its training data); for the incumbent alone it
  needs the account to accept the dataset's terms on Hugging Face.
