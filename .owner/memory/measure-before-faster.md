---
name: measure-before-faster
status: open
updated: 2026-11-30
---

# Is each HKS gate a valid stand-in for the user's post-edit distance?

## What we know

The primary outcome is `file:cutdeck/edit_distance.py`: edits per final body minute from an agent
build to the user's final save, matched in source time. Its A/A is exactly 0.0 on 3 1RaceClub days with edits then stable
saves (the final against every save after the last edit), and 0.0 on 3 more where nobody edited. Saves taken mid-edit read 6.7 to 153.
`file:tools/ruler_audit.py` runs the challenge set (faults at the drafts' dose, every gate and the
outcome on every mutant), the per-draft outcome, and the A/A and MDE table. Round 1's pass lines
are locked in `file:projects/hks/gates/prereg/round-01.json`. Full write-up: `file:docs/MEASUREMENT.md`.

The outcome needs only the saves: on this machine they are on F:\Me\Works, and `file:tools/harvest.py` snapshots them and fills the `outcome` table (11 drafts, 13.2 to 32.2 edits per minute). The gates still need G:: the projects link media there, and the main `transcriber.db` holds HKS transcripts for all 17 HKS days (27 jobs, 1.0.1; checked 2026-12-01, the 2026-11-30 note that it held none was wrong). G: is mounted on this machine since 2026-11-30.

## Tried

| Date | Tried | Result | Verdict | Evidence |
|---|---|---|---|---|
| 2026-11-30 | Round 1 Q1, HKS A/A (`tools/outcome_aa.py`) | 0.0 on all 83 saves whose `cut_hash` equals the final's, 14 days; Q2-Q5 wait on G: and the HKS transcripts | pass | `file:projects/hks/gates/evidence/round-01-q1-aa.json` |
| 2026-11-30 | `tools/harvest.py --root G:\Me\Works --root E:\Me.Tasks`: caption gold (`cutdeck/caption_gold.py`) from every day's final | 172 clips, 520 cues from 17 folders (CFD 96-99, 1RaceClub, 2 others), 1075 dropped; rerun writes nothing; not in the gated set (agent-placed text, possible translations) | worked | PR #270 |
| 2026-11-30 | `tools/harvest.py --root F:\Me\Works`: snapshot every HKS save, score each listed build | 11 drafts on 4 days, 13.2-32.2 edits/min, equal to `ruler_audit outcomes`; rerun adds nothing | worked | `python tools/harvest.py --list` |
| 2026-11-29 | Gate table from the backtest (14 finals, 10 drafts) | `same_frame_share` between-day SD 0.118, two-group MDE 0.125 at 14 days, draft-day mean 0.26 above finals, about 5 days per group (planning); `near_miss_covers` a rare-event detector (6852 days as a mean); `source_repeats` 0 on every final. A first version fed a median gap to a one-sample formula and said 62 days: wrong | measured | `python tools/ruler_audit.py table` |
| 2026-11-29 | `visible_cuts_in_speech` as a gate | Circular (same `lv.QUIET` as the agent's cut finder) and does not separate (drafts 5-27, finals 4-27) | retired | `file:projects/hks/gates/registry.json` |
| 2026-11-29 | Onset ruler in `transcribe/eval/timing.py` | Scored the snap against onsets from the same RMS rule; tune and heldout shared sources | removed, `_run` kept for the judge | `file:docs/MEASUREMENT.md` |
| 2026-11-29 | Fault sizing in `tools/hks_gates_mutate.py` (`need()`) | Sized each fault to cross its own gate's line, so kills there were certain | replaced by draft doses in `ruler_audit` | `file:tools/ruler_audit.py` |

## Retry when

- On the machine with G: and the HKS transcripts: `ruler_audit challenge --root G:\Me\Works`, the backtest, then `table --outcomes`. Never run challenge here on F:: missing sources are skipped and every gate reads as killing nothing.
- 6 source days have a draft and a final (round 1's minimum for the prediction question).
