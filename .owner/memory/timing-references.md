---
name: timing-references
status: open
updated: 2026-12-02
---

# Is there a timing reference the user made, for word and cue edges?

## What we know

Not yet. The timing judge (`transcribe/eval/judge/`) is scored against agent marks (rank 3): master
gives 67.9% of 271 tune edges within one frame, A/A 0. The user's Praat files in
`E:/Me/5.Claude/timing-judge-labels` hold 1 point in 35 files (2026-12-02). Their razor cuts feed the
edge ruler (`file:scripts/timeline_listen/edge_ruler.py`) but judge the planner, not word edges.

## Tried

| Date | Tried | Result | Verdict | Evidence |
|---|---|---|---|---|
| 2026-12-02 | Search the user's saved caption tracks (196 saves with captions, 20 days; Auto-Save series) for agent SRT cues the user re-timed | Singapore: 155 cues matched, 0 re-timed (text edits only). CFD99 Short 1: about 5 boundaries moved 60-700 ms, not attributable to the user. Other days moved cues with cut changes, not re-timing. Sequence markers (1,599) are topic notes, not sound edges | no clean rank-1 cue reference | `output/loop-20261202/r0/timing/` (match_mode.txt, series.txt) |

## Retry when

- The user marks Praat pairs (the judge's 26 clips; `transcribe/eval/judge` has a script that opens each unmarked pair).
- A day where the user re-times imported captions by hand; check the helper command log for that day first, so agent moves are not counted.
