---
name: window-token-cap
status: worked
updated: 2026-11-29
---

# Engine A windows cut off at the decoder's token limit

## What we know

faster-whisper 1.2.1 hands CTranslate2 `max_length` 448 and gets at most half of it back: 224 tokens
per window. Thai costs about one token per character, so dense windows stopped mid-word, often
mid-character (U+FFFD in 30 of 87 stored jobs). Raising the limit to 880 (440 tokens, inside the
decoder's 448 positions) lets the windows finish. A window that loops is decoded again at 448. The
kept design and its numbers are in `file:docs/ENGINES.md` ("Token limit per window") and the
commits on branch `worktree-redesign-overnight`.

## Tried

| Date | Tried | Result | Verdict | Evidence |
|---|---|---|---|---|
| 2026-11-29 | Capped window: cut back to the last word start, re-decode from there with no lead-in | Gold `cer_thai` 0.0530 -> 0.0553: "ภรรยา" recovered in Short3, but "นะครับ" and "เนี้ย" lost in the yt clip (the decode skipped the words it started on) | failed | Harness on the 4 gold clips, `transcribe.eval.errors` diff of dumped hypotheses |
| 2026-11-29 | Capped window: drop only the broken piece, re-decode from the window's end | Gold unchanged (0.0530); the broken character went, the word stayed lost | failed | Same |
| 2026-11-29 | Capped window: re-decode from 4 s before the cut, join with `cut_seams` + `stitch` at the overlap midpoint | On the 41-min F1 file a looping re-decode ("แป๊กแป๊าม") replaced 6 s of real speech | failed | Before/after diff of the file's cues in scratch DBs |
| 2026-11-29 | Loop test by Whisper's compression ratio (> 2.4) to send looping windows back to 448 | Most long loop-free Thai windows compress past 2.4 (every Thai character's UTF-8 bytes share a prefix): F1 file lost 463 chars against the old decode | failed | Same diff |
| 2026-11-29 | Capped window: re-decode with 4 s lead-in, joined at the cut-off word only when the lead-in matched (normalized distance <= 0.5) and the rest did not loop | Worked under the 224 cap (gold 0.0530 -> 0.0507). After the limit was raised it ran on 0-4 windows per file; removing it changed three files by +3, -11, 0 chars and gold not at all, so it was removed | dropped | Ablation runs on the F1, tiw spa and talk-show files |
| 2026-11-29 | Mapping segments to windows by start with 1 ms slack | Segment starts are rounded to 10 ms frames, so a segment landed in the previous window and was stitched twice ("เหเหมมือนอน") | failed | `decode_spy` over the F1 file: 4 windows held two segments |

## Retry when

- faster-whisper or CTranslate2 changes how `max_length` maps to generated tokens (re-run the probe:
  `max_new_tokens` 300 gave 152 tokens).
- A bias prompt is used in production: prompted decodes keep the 224 limit, so they still hit it.
