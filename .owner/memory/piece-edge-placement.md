---
name: piece-edge-placement
status: mixed
updated: 2026-12-02
---

# Where should the planner put a piece's In and Out so they match the user's own cuts?

## What we know

The ruler is `file:scripts/timeline_listen/edge_ruler.py` over `file:scripts/timeline_listen/edge_set.json`:
10 of the user's hand cuts (projects with no CutDeck rough cut), 864 edges, halves split by recording
day (tune 4 days, heldout 3). Reference rank 1. Pass lines and results are in
`file:scripts/timeline_listen/EDGE_RULER.md`. With 30 ms of pause before the In and 60 ms after the
Out (`commit:002516e`, merged in #199; proved live 2026-11-29), 58.6% of heldout edges sit
within one 30 fps frame of the user's. Out edges are centred but spread (median 0, about half within
a frame), and about 10% of edges miss by more than 200 ms, mostly where the user cut inside a word.

## Tried

| Date | Tried | Result | Verdict | Evidence |
|---|---|---|---|---|
| 2026-12-02 | Ceiling: the user's own edge repeatability across two of their cuts of the same source (prereg `file:scripts/timeline_listen/prereg/edge-ceiling-01.json`) | 96-98% of pairs are inherited edges (child sequences keep the parent's razor cuts); on the 19-21 edges the user re-decided, user vs user within a frame 30-45%, planner 33-75% on the same edges | unmeasured (needs independent re-cuts) | `file:scripts/timeline_listen/prereg/edge-ceiling-01.results.json` |
| 2026-12-02 | Picture rule for HKS in-sound misses: do the user's edges sit on source shot changes? (ffmpeg scene scores, 10 HKS tune media, 9.6 h) | 1.4% of edges within a frame of a shot vs 0.8% chance; a snap-to-shot rule nets -0.1 to -1.7 pts, oracle under +1 pt | failed (the user does not cut on the picture) | `output/loop-20261202/r1/why/analysis_hks-tune.txt` |
| 2026-12-02 | airesearch CTC checkpoint against the user's cuts (prereg `file:scripts/timeline_listen/prereg/edge-ctc-01.json`) | Closed before scoring: the swap moves about 10% of planned edges (7/76 HKS), so a true +2 pt effect would pass 28-39%; `retime --force` over aligned words keeps the old ends | not run (below the pass line's power) | `file:scripts/timeline_listen/prereg/edge-ctc-01.results.json` |
| 2026-11-29 | Grow the edge ruler from 2 cuts (150 edges) to 10 cuts: transcribe 8 pre-CutDeck hand-cut sources into a worktree copy of the store | 864 edges; pad 60 vs 120 resolves on heldout +29.0 pts [+12.5, +38.5], 122 better / 4 worse | worked | `edge_ruler.py run --pads 60,120`, then `compare 120/0 60/0 --split heldout` |
| 2026-11-29 | Pause before the In apart from the Out: In picked on tune from {0, 20, 30, 40, 50}, Out kept at 60 | Tune best 30 (In hits 121 → 152 of 222). Heldout scored once: 42.6% → 58.6% within a frame, +16.0 pts [+10.6, +20.0], 65 better / 0 worse. Out unchanged, planned In edges in sound 42 → 42 | worked | `edge_ruler.py run --pads 60:60,30:60 ...`, `compare 60/60/0 30/60/0`; `commit:002516e` |
| 2026-11-29 | Out pause search {40, 50, 80, 100} against 60, In at 30 | Tune best 40, +0.9 pts (114 vs 110 of 222 Out hits); under the 2-point bar set first, so heldout not scored | failed | `edge_ruler.py run --pads 30:60,30:40,30:50,30:80,30:100` |
| 2026-11-29 | Live Premiere proof of `pad_in_ms` (plan_pieces through the helper, copy of the 20260713 project, 6 of the user's pieces) | Live planned Ins equal the offline ruler's on all 12 edges (30 and 60); within a frame of the user's 4/6 at 30 vs 2/6 at 60; built sequence read back equal (0 mismatches) | worked | `cdv.py call plan_pieces ... pad_in_ms`, run `20261129-093046-pad-in-30` (output/, not committed) |
| 2026-12-01 | Grow the ruler with 10 HKS hand-cut days (14 sources re-decoded at 1.0.3 into a store copy); ruler fixes first: razor cuts merged, whole-file clips dropped, one edge per (file, side, time), window one frame at the source's rate | 3,188 unique HKS edges (tune 6 days, heldout 4). The 1RaceClub In-pad effect does not carry over: on HKS heldout, In 60 → 30 is -1.1 pts [-1.8, -0.4], 0 of 4 days better. HKS at 30:60: In 61-66%, Out 38-47% within a frame | HKS kept as a separate set | `commit:39829216`, EDGE_RULER.md round 4 |
| 2026-12-01 | HKS pads: grid In {30,60,90,120} x Out {0,20,40,60} on HKS tune, best scored once on HKS heldout | Tune best 60:0, +4.2 pts. Heldout +1.1 [-0.2, +2.9], per day 0.0, -0.6, +0.8, +3.7. Out hits on heldout unchanged at Out 0, the only Out pad scored there (208 of 510 Outs moved; 30 gained a hit, 30 lost one) | failed | `commit:2b5731fd`, EDGE_RULER.md round 5 |

## Retry when

- First: the ruler's store words carry no `start_by`, so `fit_to_sound` tightens every planned edge, while a transcript made at master keeps CTC and snap edges (planned In moved on 13 of 24 edges of job 88). Re-score the master pads on words re-timed at master before trusting the starting line (`file:scripts/timeline_listen/EDGE_RULER.md` caveat).

- Any pad, aligner or picture rule: first measure the ceiling from independent re-cuts (the user cutting the same words twice from scratch). Uniform settings failed three times (Out pad, HKS pads, vertical Rough Cut pads); a CTC checkpoint swap was closed unscored because it moves only about 10% of planned edges. The only user-vs-user data (21 re-decided HKS edges, n about 20 and biased toward edges the user chose to change) agrees no better than the planner.

- HKS Outs: about a quarter are planned more than 240 ms before the user's, who ran on into the next word or cut inside it. A pad cannot reach them; retry with an Out rule that reads the next word or the picture, or when a fresh hand-cut HKS day adds heldout.

- Out pause: the set grows (HKS finals once G: is mounted, or more hand-cut days), so a 1-point
  change can resolve; or the Out rule changes shape (for example, by the length of the pause after
  the last word: where the next word follows within 100 ms, the user's Out runs a median 60 ms past
  where the planner stops, but the two halves disagree on whether that edge is in sound).

<!-- Index line in INDEX.md, under 150 characters:
- [mixed] [Piece edge placement](piece-edge-placement.md) — 10-cut ruler; In pad 30 ms +16 pts heldout; Out pad search no gain
-->
