---
name: measure-before-faster
status: open
updated: 2026-12-02
---

# Is each HKS gate a valid stand-in for the user's post-edit distance?

## What we know

The primary outcome is `file:cutdeck/edit_distance.py`: edits per final body minute from an agent
build to the user's final save, matched in source time. Its A/A is exactly 0.0 on 3 1RaceClub days with edits then stable
saves (the final against every save after the last edit), and 0.0 on 3 more where nobody edited. Saves taken mid-edit read 6.7 to 153.
`file:tools/ruler_audit.py` runs the challenge set (faults at the drafts' dose, every gate and the
outcome on every mutant), the per-draft outcome, and the A/A and MDE table. Round 1's pass lines
are locked in `file:projects/hks/gates/prereg/round-01.json`. Full write-up: `file:docs/MEASUREMENT.md`.

The outcome needs only the saves: on this machine they are on G:\Me\Works (F:\Me\Works no longer exists, checked 2026-12-02; 1RaceClub saves are under E:\Me\2.Tasks), and `file:tools/harvest.py` snapshots them and fills the `outcome` table (11 drafts, 13.2 to 32.2 edits per minute). The gates still need G:: the projects link media there, and the main `transcriber.db` holds HKS transcripts for all 17 HKS days (27 jobs, 1.0.1; checked 2026-12-01, the 2026-11-30 note that it held none was wrong). G: is mounted on this machine since 2026-11-30.

## Tried

| Date | Tried | Result | Verdict | Evidence |
|---|---|---|---|---|
| 2026-12-02 | Where the user's edits go (11 drafts, 5,360 edits) and an oracle per bucket | Pieces added 30%, cuts inside a build piece 18.7%, cover edits 15.7%, pieces dropped 9.9%, edges moved 21% (true trims under 2 s: 11%). Oracle: selection 9.6/min (38%), edges 1.1-2.8/min (4-11%), both 14.3/min. Of the in-piece cuts, 52% remove real words, 21% remove pauses under hks_tighten's 0.6 s, only 1.2% (at most 3.7%) are sound with no words, so untranscribed fillers are not the cause | measured | `output/loop-20261202/r0/timeline/oracle_and_mde.txt`, `output/loop-20261202/r1/why_split/table.log` |
| 2026-12-01 | Round 1 Q2-Q5 on G: (15 finals, heldout 1002/1109/1118 opened once) | Every gate passes every real heldout final. Q3 kills: `same_frame_share` 6/9 (0.371 dose under its line), `source_repeats`, `draft_labels`, `body_range` 3/3, `near_miss_covers` unmeasured (dose reached on 0/15). No gate kills `dropped_context` (0/15); outcome sees it 15/15. Q4 inconclusive by rule (3 paired days of 6) | no gate validated, none removed; `draft_labels` passes as a process gate | `file:projects/hks/gates/prereg/round-01.results.json` |
| 2026-11-30 | Round 1 Q1, HKS A/A (`tools/outcome_aa.py`) | 0.0 on all 83 saves whose `cut_hash` equals the final's, 14 days; Q2-Q5 wait on G: and the HKS transcripts | pass | `file:projects/hks/gates/evidence/round-01-q1-aa.json` |
| 2026-11-30 | `tools/harvest.py --root G:\Me\Works --root E:\Me\2.Tasks`: caption gold (`cutdeck/caption_gold.py`) from every day's final | 172 clips, 520 cues from 17 folders (CFD 96-99, 1RaceClub, 2 others), 1075 dropped; rerun writes nothing; not in the gated set (agent-placed text, possible translations) | worked | PR #270 |
| 2026-11-30 | `tools/harvest.py --root F:\Me\Works`: snapshot every HKS save, score each listed build | 11 drafts on 4 days, 13.2-32.2 edits/min, equal to `ruler_audit outcomes`; rerun adds nothing | worked | `python tools/harvest.py --list` |
| 2026-11-29 | Gate table from the backtest (14 finals, 10 drafts) | `same_frame_share` between-day SD 0.118, two-group MDE 0.125 at 14 days, draft-day mean 0.26 above finals, about 5 days per group (planning); `near_miss_covers` a rare-event detector (6852 days as a mean); `source_repeats` 0 on every final. A first version fed a median gap to a one-sample formula and said 62 days: wrong | measured | `python tools/ruler_audit.py table` |
| 2026-11-29 | `visible_cuts_in_speech` as a gate | Circular (same `lv.QUIET` as the agent's cut finder) and does not separate (drafts 5-27, finals 4-27) | retired | `file:projects/hks/gates/registry.json` |
| 2026-11-29 | Onset ruler in `transcribe/eval/timing.py` | Scored the snap against onsets from the same RMS rule; tune and heldout shared sources | removed, `_run` kept for the judge | `file:docs/MEASUREMENT.md` |
| 2026-11-29 | Fault sizing in `tools/hks_gates_mutate.py` (`need()`) | Sized each fault to cross its own gate's line, so kills there were certain | replaced by draft doses in `ruler_audit` | `file:tools/ruler_audit.py` |

## Retry when

- A round-2 prereg for `near_miss_covers` needs a dose the finals can reach (round 1's 20% of sound cuts was reached on 0 of 15 finals).
- A gate for `dropped_context`: round 1 found none, and only the outcome sees it.
- 6 source days have a draft and a final (round 1's minimum for the prediction question).
