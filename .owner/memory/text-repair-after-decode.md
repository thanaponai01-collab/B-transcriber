---
name: text-repair-after-decode
status: partial
updated: 2026-11-28
---

# Can a language model repair English terms in the transcript text, after decoding, without audio?

## What we know

Yes for recall, not yet clean on invention. A strong model that reads only cue text and the file
name restores far more English F1 terms than any decoder-side lever did, and barely touches Thai
text. It cannot bring back words the decoder dropped: on the Singapore clip the English words are
missing from the text with the Thai around them intact. Owner ruling 2026-11-28: driver nicknames are
Latin too (พี่จอร์จ -> พี่ George). Two blind runs of a Claude Fable 5.2 sub-agent agree on 23 edits.
Design: `file:docs/engine-ear-reader.md`.

## Tried

| Date | Tried | Result | Verdict | Evidence |
|---|---|---|---|---|
| 2026-11-28 | Fresh agent, blind to audio, references and term list, returns span substitutions for the 85 term-recall cues and the 4 gold clips. Pass line set first: Latin gain CI above 0 and at least +0.10; at most 3 unmatched Latin runs; gold `cer_thai` at most 0.058 | Latin recall 0.082 -> 0.377 (5 -> 23 of 61), paired CI [+0.17, +0.42]: pass. Gold `cer_thai` 0.0530 -> 0.0553: pass. Unmatched Latin runs 1 -> 10: fail (4 are nicknames the reference keeps in Thai, 3 outside the scored cue, 2 likely wrong "Perez" at confidence 0.4) | partial | Branch `engine/text-repair`, `file:transcribe/eval/text_repair/`: `PASSLINE.md`, blind inputs, `edits_blind.json`, `score_terms.py`, `score_gold.py` (needs `dump_gold.py` run first), `repair_all.json` |
| 2026-11-28 | Same test after the nickname ruling: 5 references changed (66 terms), second fresh reader told the ruling and "replace only what was heard" | Baseline 0.076. Run 1 rescored 0.409, 6 unmatched. Run 2 0.394, CI [+0.20, +0.44], 4 unmatched (3 names outside the scored span, uncheckable from text; line of 3 missed by one). Gold `cer_thai` 0.0553 both runs, only because the Singapore gold reference keeps จอร์จ in Thai | partial | Same folder: `edits_blind2.json`, `repair2_all.json`, `baseline_v1.json` (before the ruling) |
| 2026-11-28 | Second listen: Engine A decodes the same windows with `language: en`; a third blind reader gets Thai text + that English decode and may insert a term into a gap. Pass line set first: gain CI over run 2 above 0, Singapore at least 5 of 19, at most 6 unmatched, gold `cer_thai` at most 0.058 | English decode alone holds 35 of 66 terms among 252 unmatched runs (it translates the Thai). Merged: 0.652 (43 of 66), gain over run 2 CI [+0.15, +0.36]; Singapore 13 of 19; gold `cer_thai` 0.0553, `wer_latin` 0.923 -> 0.231, BER 1.0 -> 0.313 (same clip as Singapore). Unmatched 8: fail by 2 (3 outside the scored span, 1 "จุด Start ก่อน" against the gold reference) | partial | Same folder: `listen_en.json`, `blind3_*.json`, `edits_blind3.json`, `repair3_all.json`, `dump_gold_en.py` |
| 2026-11-28 | Run 4: the second-listen test again with invented examples only, because run 3's instructions quoted test cue singapore-08. Compared with run 1 rescored | All 66: 0.409 -> 0.636 (42), CI [+0.11, +0.35]. Singapore 1 -> 13 of 19. Purity 26 -> 29 of 47, CI [-0.04, +0.18]: not shown. Unmatched 8: fail. Gold as run 3. So the gain is the one Singapore minute, whose references the author had read | partial | `edits_blind4.json`, `repair4_all.json`; the run-3 row above is not a clean result |

## Retry when

- Next: listen to the 3 unmatched names; fix the Singapore gold reference (จอร์จ) with a re-baseline.
- Next: listen to the unmatched names (Max, Leclerc, Verstappen, Late, Qualifying, Monza, จุด Start); run the English listen only on spans the reader marks, and measure the time.
- A second referenced clip with dropped English exists (owner corrects one more minute): the second listen is proven on one clip only.
- Write reader instructions with invented examples only; never quote a test cue.

<!-- Index line in INDEX.md, under 150 characters:
- [partial] [Text repair after decode](text-repair-after-decode.md) — blind reader lifts Latin term recall 0.08 -> 0.38; 2+ invented names
-->
