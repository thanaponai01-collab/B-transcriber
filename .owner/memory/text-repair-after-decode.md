---
name: text-repair-after-decode
status: partial
updated: 2026-11-28
---

# Can a language model repair English terms in the transcript text, after decoding, without audio?

## What we know

Yes for recall, not yet clean on invention. A strong model that reads only cue text and the file
name restores far more English F1 terms than any decoder-side lever did, and barely touches Thai
text. It cannot bring back words the decoder dropped (Singapore clip stays 0 of 18). The owner's
references keep nicknames after พี่ in Thai (พี่แม็ก, พี่จอร์จ, คิมมี่); a reader without that rule
Latinises them. Design: `file:docs/engine-ear-reader.md`.

## Tried

| Date | Tried | Result | Verdict | Evidence |
|---|---|---|---|---|
| 2026-11-28 | Fresh agent, blind to audio, references and term list, returns span substitutions for the 85 term-recall cues and the 4 gold clips. Pass line set first: Latin gain CI above 0 and at least +0.10; at most 3 unmatched Latin runs; gold `cer_thai` at most 0.058 | Latin recall 0.082 -> 0.377 (5 -> 23 of 61), paired CI [+0.17, +0.42]: pass. Gold `cer_thai` 0.0530 -> 0.0553: pass. Unmatched Latin runs 1 -> 10: fail (4 are nicknames the reference keeps in Thai, 3 outside the scored cue, 2 likely wrong "Perez" at confidence 0.4) | partial | Branch `engine/text-repair`, worktree `output/text_repair/` (gitignored): `PASSLINE.md`, `edits_blind.json`, `score_terms.py`, `score_gold.py`, `repair_all.json` |

## Retry when

- Next: add the nickname rule, pick a confidence floor on half the set and score the other half.
- A second listen in `language: en` on spans the reader marks as nonsense (for dropped terms).
- More held-out terms exist: 61 terms give wide intervals.

<!-- Index line in INDEX.md, under 150 characters:
- [partial] [Text repair after decode](text-repair-after-decode.md) — blind reader lifts Latin term recall 0.08 -> 0.38; 2+ invented names
-->
