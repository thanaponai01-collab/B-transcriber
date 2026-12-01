---
name: rough-cut-presets
status: open
updated: 2026-12-02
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
| 2026-12-02 | HKS made scorable: drop the raw parked after the first 30 s A1 gap (prereg `file:scripts/timeline_listen/prereg/pause-hks-01.json`) | identity and planted checks pass; heldout 116 removed pauses; aggressive vs standard per heldout day -1.77, +0.76, -0.06, -0.56; over runs are 85-95% of what is left | HKS countable, resolution failed, not validated (removed pauses swing with the word store); HKS keeps pauses Rough Cut cuts | `file:scripts/timeline_listen/prereg/pause-hks-01.results.json` |
| 2026-12-02 | Smaller pads for vertical 1RaceClub (prereg `file:scripts/timeline_listen/prereg/pause-02.json`): aggressive with pads 20/30, 10/15, 0/0, and 20/30 with a 150 ms threshold, on tune | aggressive 19.7; arms 19.9, 20.7, 21.9, 22.5 edits/min (base minus arm -0.2 [-2.4, +4.3] at best); under runs 58 -> 28 but over runs 41 -> 82 | failed at the tune gate, heldout not opened: the user keeps ~120 ms around words as often as they trim it | `file:scripts/timeline_listen/prereg/pause-02.results.json`, `output/loop-20261202/r1/adv_a/` |
| 2026-12-01 | aggressive vs standard, 1RaceClub vertical hand cuts | heldout 16.9 vs 23.8 edits/min, +6.9 [+1.6, +11.8] over 3 days; tune +4.8 [+1.3, +9.0] | worked (aggressive better; ruler resolves) | `file:scripts/timeline_listen/PAUSE_RULER.md` round 1 |
| 2026-12-01 | Score HKS finals (`1 YOUTUBE D1`) | every source 0 removed pauses: the raw broadcast is parked on A1 beside the cut | failed (not scorable yet) | same, amendment (cut at 0-1118 s, raw parked from 2132 s on 1118) |

## Retry when

- Smaller uniform pads: done 2026-12-02, failed (over runs rise as fast as under runs fall). Retry only with a pad that depends on something the ruler can show predicts the user (the next sound, the word, the speaker), and score disagreement time beside the run count.
- HKS: scorable since 2026-12-02 (1.0.3 store copy). Next: a gentler overlay (longer min_silence) on HKS tune, since over runs dominate; or score hks_tighten's own plan.
- Long-form YouTube: those finals were cut from a CutDeck rough cut; score them as the job's `cuts.json`
  against the day's final, if the job folders still exist.
