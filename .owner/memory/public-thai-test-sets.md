---
name: public-thai-test-sets
status: open
updated: 2026-12-02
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
| 2026-12-02 | Re-rank the decoder's top-5 per window with a Thai wav2vec2 CTC score (prereg `file:transcribe/eval/prereg/nbest-ctc-01.json`) | Top-5 oracle -0.0125 T2 on tune; best re-rank (airesearch, lambda 0.5) -0.0040 [-0.0048, -0.0026], 6/1 videos, insertion runs -10% | failed the tune bar (0.009), no change; best of 6 arms on 9 videos, not resolved | `file:transcribe/eval/prereg/nbest-ctc-01.results.json` |
| 2026-12-02 | Root cause of TVSpeech deletion runs on tune (CTC-located; segments, windows, filters checked) and an oracle re-decode of the deleted regions | Filters never fire (no segment no_speech > 0.1, none below -1 logprob; filters off = identical). 57% of deleted chars are skipped inside confident kept segments, about 40% are fillers and particles (engine writes เอ่อ 3 times vs 46). Re-decoding the regions alone recovers about 0.006-0.007 CER (T2), at the 0.0075 tune MDE. On the user's HKS files the engine does write fillers (288 tokens in 4 files) | decoder-side drops ruled out with this model; deletions are a verbatim-style gap | `output/loop-20261202/r0/text/` (an3_out.txt, an4_out.txt) |
| 2026-12-01 | Ingest VAD `vad_threshold` 0.35 → 0.20 / 0.10 / 0.02 on TVSpeech (spans checked to change) | tune 0.10 +0.0114 [+0.0025, +0.0172]; heldout +0.0019 [−0.0002, +0.0047], 6/9 better; deletion runs −3% on heldout; gold output identical | failed (a); VAD is a small share of the dropped speech | `file:transcribe/eval/PUBLIC_SETS.md` round 4, `output/loop-20261201/r6/` |
| 2026-12-01 | Typhoon large-v3 retry, numerals scored as words on every side (`tools/tvspeech/numwords.py`) | FLEURS gap +0.0256 → +0.0032 [+0.0006, +0.0060]; 341 better / 348 worse; residual split between digit and no-digit utterances | failed non-inferiority (+0.005) at step 2 | `file:transcribe/eval/PUBLIC_SETS.md` round 5, `output/loop-20261201/r7/` |
| 2026-12-01 | TVSpeech as a rank-2 ruler: A/A, MDE, reproduce a published number | A/A 0; MDE 0.004-0.008; Typhoon large-v3 6.04% vs published 6.32%; incumbent 0.149 [0.117, 0.181] | worked | `file:transcribe/eval/PUBLIC_SETS.md` round 1, `output/tvspeech/out/` |
| 2026-12-01 | Typhoon large-v3 as Engine A (re-probe on the TVSpeech evidence; gold, then FLEURS adverse, then HKS edge ruler) | Gold: no confirmed regression, every point estimate worse, English terms written in Thai script. FLEURS: +0.026 [+0.021, +0.031] worse, a numeral convention (ties without digits). TVSpeech without digits still 0.124 vs 0.062. 1.4x slower, VRAM 4.8 → 7.0 GB | failed | `file:transcribe/eval/PUBLIC_SETS.md` round 2 |
| 2026-12-01 | Engine VAD threshold 0.35 vs 0.20 / 0.10, picked on 9 TVSpeech tune videos | Both slightly worse (0.1379 → 0.1387 / 0.1384); deletion-run characters 4,089 in every arm. The knob was mostly inert: the engine windows on the ingest VAD spans (top-level `vad_threshold`), which were identical across arms | inconclusive (wrong knob) | `file:transcribe/eval/PUBLIC_SETS.md` round 3 |

## Retry when

- Dropped speech on TVSpeech: not with this model. Done 2026-12-01 (ingest VAD, failed heldout) and 2026-12-02 (filters never fire; same-model re-decode of the dropped regions gains 0.006-0.007, at the MDE). Only a model that writes fillers and particles verbatim reaches the 0.04 ceiling, and the user's own files already carry fillers.

- Typhoon: only on the user's material: the HKS edge ruler with both engines (round 5 step 3, about 80 min GPU), with the user's OK on 1.4× time, +2 GB VRAM and Thai-script English terms. Public sets cannot settle it (FLEURS within half a point once numerals are words; TVSpeech carries a home advantage).
- GigaSpeech2 would add nothing clean for Typhoon (it is in its training data); for the incumbent alone it
  needs the account to accept the dataset's terms on Hugging Face.
- N-best re-ranking: retry with a richer candidate set (top-10 or temperature samples) or a second picker signal; the CTC pick takes about a third of the top-5 oracle.
