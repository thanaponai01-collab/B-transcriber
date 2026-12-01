---
name: rough-cut-presets
status: open
updated: 2026-12-01
---

# Which Rough Cut preset leaves the user the fewest pause edits?

## What we know

The ruler is `file:scripts/timeline_listen/pause_ruler.py` over `file:scripts/timeline_listen/pause_set.json`
(the user's hand cuts with no CutDeck rough cut, one pinned finished sequence each). Outcome: pause
edits per minute of kept, scored time; lower is better. Presets live in `file:cutdeck/rough_cut_presets.yaml`.
Round 1 scored only the vertical 1RaceClub cuts (10 files, 7 days): the user cuts tighter than either
preset, and most of what is left is ~120 ms of pause that Rough Cut keeps (aggressive: 97 of 131 such runs are its 40/60 ms pads beside a pause it cut, 34 are pauses under 250 ms it never cuts).

## Tried

| Date | Tried | Result | Verdict | Evidence |
|---|---|---|---|---|
| 2026-12-01 | aggressive vs standard, 1RaceClub vertical hand cuts | heldout 16.9 vs 23.8 edits/min, +6.9 [+1.6, +11.8] over 3 days; tune +4.8 [+1.3, +9.0] | worked (aggressive better; ruler resolves) | `file:scripts/timeline_listen/PAUSE_RULER.md` round 1 |
| 2026-12-01 | Score HKS finals (`1 YOUTUBE D1`) | every source 0 removed pauses: the raw broadcast is parked on A1 beside the cut | failed (not scorable yet) | same, amendment (cut at 0-1118 s, raw parked from 2132 s on 1118) |

## Retry when

- Smaller pads for vertical 1RaceClub (the pads, not the 250 ms threshold, are most of what is left): preregister on tune, open heldout once; watch the over runs.
- HKS: a rule that drops the raw parked after the cut (pieces after the first long timeline gap on A1).
- Long-form YouTube: those finals were cut from a CutDeck rough cut; score them as the job's `cuts.json`
  against the day's final, if the job folders still exist.
