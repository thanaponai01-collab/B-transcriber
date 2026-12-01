---
name: rough-cut-apply-engines
status: open
updated: 2026-12-01
---

# How should Rough Cut apply its cut list in Premiere?

## What we know

The bakeoff harness is `file:scripts/apply_engines/` on `branch:proto/apply-engines` (PASS_LINE.md was written before
the full runs). Input: job 3826e209's 150 ms list (1,407 cuts) on `Editing` (2 h, 4 V + 7 A lanes), in copies of
`20260130 RENAME template - Copy_1.prproj`, each run in a freshly started Premiere 27.0.

- Control (today's clone razor, `cut_copy`), 3 fresh runs: 62.0 / 63.5 / 63.5 s, +7.9 / +8.0 / +7.9 GB commit,
  18 / 18 / 22 undo steps. Reads 27-29 s, razor 22.6 s, remove 2.4 s, moves 0.4 s, read-back 3.3-3.8 s.
- Round trips, 100 each, focus set once, timed until a read shows the edit (`roundtrip.json`): set_playhead 24 ms,
  set_in_out 8 ms, raw-posted Sequence > Extract 139 ms, raw-posted Add Edit to All Tracks 110 ms. Through the
  helper's `menu_command` (refocuses every call) both take ~580-595 ms. 0 misses in 400 posts.
- A UXP Out mark is exclusive for Extract: In = a, Out = b removes frames a..b-1 (Out = b-1 removed one frame short).
- A Premiere auto-save swallowed one posted Add Edit (15:18:28): a menu engine needs a landing check and a backoff.

- Real project (108-min `_Synced` of 20261130 - 3, media online, 1,195 cuts): control 50-72 s, +4.0 to +6.3 GB;
  In/Out + Extract 1,137 s, +1.4 GB, saved copy / cuts in sound / mixdown all equal to the control (met the pass line).
- The control (`cut_copy`) failed intermittently on a copy of the Short `tt` (stale handle in "trim razor fillers", 4 of 5) and left
  the Short's V6 transitions at their old times in both copies checked; Extract keeps them on their clips (PREMIERE_FACTS).

## Tried

| Date | Tried | Result | Verdict | Evidence |
|---|---|---|---|---|
| 2026-12-01 | Add Edit to All Tracks at every cut edge (set_playhead + raw-posted menu, landing read per edge), then the clone engine's remove + move on the razored copy | Same frames as the control at 10, 100 and 1,000 cuts. 1,000 cuts: ~169 s (resumed), +2.65 GB vs control 39 s, +5.3 GB. Full 1,407: per-edge cost grew from 0.06 s to ~1.7 s as pieces piled up (1,339 of 2,814 edges in ~13 min, +3.4 GB at under half); stopped by the preregistered stop rule | failed (30-50x slower, memory not under half the control's). On the real layered Short its batch step (the control's code) hit the control's stale handle; its first landing check also missed edges that fall in a gap on A1 (fixed: check every track) | `output/verify-cutdeck/runs/20261201-143000-apply-engines/` (ladder.jsonl, offline-journals/, roundtrip.json) |

## Retry when

- Add Edit: only with a razor that needs no playhead round trip per edge (native razor in 27.1, or a Control Surface
  batch). The per-edge cost grew with the piece count; whether that is the Add Edit or the per-edge read was not split.
