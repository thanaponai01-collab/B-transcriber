---
name: cutdeck-command-speed
status: open
updated: 2026-11-30
---

# Where a `premiere_*` command's wait goes, and what cuts it

## What we know

- Ruler: `file:tools/helper_log.py` (nesting, caller split, read size), panel `timings` from `read_timeline` and `cut_copy`, and the fixed replay `python tools/short_route_bench.py --route replay --large yt --small "TT russell wall v5 (Claude)" --runs 5 --cut` on a COPY of `output/short-bench/short-bench.prproj`.
- Baseline 2026-11-29 (27.0.0, 5 runs, medians): full read of 7,859 clips 4.06 s; one-minute ranged read 0.80 s; audio-only read 2.21 s; 50-clip read 0.05 s; transcript of yt 3.34 s; select 20 clips 0.56 s; cut_copy of 2 cuts 2.39 s. Answers equal across all runs.
- Inside a full read (serial reader): clip fields one after another 40%, media lookup 22%, the 4 clip times 19%. Since round 2 `read_timeline` issues every getter of every clip of a track at once: full read 2.95 -> 1.69 s, ranged 0.67 -> 0.39 s, audio 1.91 -> 1.13 s, same answers (fresh Premiere). Inside cut_copy: the save first is 87% (2.08 of 2.39 s); the cut itself ~0.1 s.
- Since round 3 the transcript-family commands (timeline_transcript, cut_words, clean_speech, plan_pieces, keep_words) read with `kind: "audio"`: transcript of yt 1.70 -> 1.10 s, same answers.
- Since round 4 `select_clips` resolves its ids with one concurrent start-time read per track (`findClips`): 20 ids 0.44 -> 0.11 s. `edit_clips` and the other `findClip` callers still scan clip by clip.
- Since round 6 `menu_command` (and `key_command`) with timeline focus wait for the focus to land (`keys.focus_settled`, cap 0.4 s) instead of a fixed 0.4 s: 0.52 -> 0.17 s. The first menu call after a helper start takes 4-5 s either way.
- The panel's hks_status poll (40% of logged calls, 34% of the log) is logged only when its answer changes, or on failure (user's choice 2026-11-29), so `helper_log.py --who poll` now counts changes, not polls.
- paste_pieces keeps its saves (about 1.1 per run, ~2.5 s of its 9.2 s): the user chose this 2026-11-29. Do not cut them for speed.
- A Premiere up 6 h read 38% slower (4.06 s) than a fresh one (2.95 s); compare variants only within one session, alternated.
- Late-session `reload_panel` hung Premiere (2026-11-29); restart Premiere rather than reload late on.
- From the log: `read_timeline` reads over 1 MB are 107 of 555 reads but 494 of 609 s; `paste_from` is 58% reads.
- The fixture's yt footage is offline, so transcript cases time the read and the missing-media check, not line building.

## Tried

| Date | Tried | Result | Verdict | Evidence |
|---|---|---|---|---|
| 2026-11-30 | `export_frame` native `.jpg` default + `scale` + `intervalMs=10` + `prune_frames(keep=30)` + caller `unlink` (`premiere_ui`, `snapshot`, `cdv`) | Scratch (`1080x1920`, n=15 alternated): PNG p50 126.9 ms (387.2 KB) -> JPG default p50 108.2 ms (p90 142.6 ms, 282.1 KB), JPG `scale=0.5` (`540x960`) p50 99.2 ms (105.3 KB, diff 2.94/255 vs LANCZOS PNG). Active `20261130` `CutDeck\Frames`: 292 PNGs / 595.8 MB -> 30 frames / 7.56 MB (78.8x smaller disk, 9.7x fewer files). Offline real frames (20261124/1130): JPG q85 is 6.9-8.7x smaller than RGBA PNG; half-res JPG is 18.4-23.1x smaller | worked | `output/verify-cutdeck/runs/20261130-153747-export-frame-10x-proof` |
| 2026-11-29 | Round 7 ruler: would one call for many export_frames save time? replay `--frames` (5 frames on the small sequence) vs set_playhead on the same sequence | export_frame 0.18-0.25 s per frame (median ~0.19); set_playhead (same round trip and lookup) 0.006 s: batching saves at most ~3% | failed (not worth building) | `output/perf-bench/r7-frames.jsonl`; rerun with the pixel check `r7-frames-pixels.jsonl`: every frame equal across 5 runs, export_frame 0.16-0.19 s median, set_playhead 0.006 s; `branch:perf/r7-frame-bench` |
| 2026-11-29 | Round 6: replace the fixed 0.4 s sleep after Window > Timelines with a check that focus left the main window and sat on a panel window 30 ms (cap 0.4 s) | menu_small 0.522 (0.51-0.54 without the first call) -> 0.167 (0.15-0.18) s, 7 runs alternated; right timeline deselected 6/6 | worked | `output/perf-bench/r6-settle.jsonl`, `r6-final.jsonl`; `branch:perf/r6-menu-focus-check` |
| 2026-11-29 | Round 5 ruler: replay `--menu` case (Edit > Deselect All, timeline focus, small sequence) | menu_small 0.53 s median (0.52-1.18); 0.4 s of it is a fixed sleep after Window > Timelines in `keys.run_focused` | worked | `output/perf-bench/r5-menu.jsonl`; `branch:perf/r5-menu-case` |
| 2026-11-29 | Round 4: clip-id lookup for select_clips. A: one id at a time, whole track's start times at once; B: ids grouped per track, one concurrent read per track | serial 0.435 (0.41-0.45), A 0.391, B 0.110 (0.10-0.12) s, 5 runs alternated; same 20 clips selected, same refusal for a missing id. Pass line written after the prototype run (process slip) | worked (B kept) | `output/perf-bench/r4-finders.jsonl`, `r4-final.jsonl`; `branch:perf/r4-find-clip` |
| 2026-11-29 | Round 3: transcript-family reads skip video tracks (`read_timeline` `kind`) | transcript_large 1.70 (1.68-1.73) -> 1.10 (1.07-1.10) s, 5 runs alternated; answers equal | worked | `output/perf-bench/r3-audio.jsonl`, `r3-final.jsonl`; `branch:perf/r3-transcript-audio-read` |
| 2026-11-29 | Round 2: `read_timeline` getters concurrent, per clip (`clip`) vs whole track at once (`track`), 5 runs alternated with `serial` | full read serial 2.95 (2.91-2.97), clip 2.04, track 1.69 (1.68-1.87) s; answers equal | worked (track kept) | `output/perf-bench/r2-readers.jsonl`, `r2-final.jsonl`; `branch:perf/r2-read-concurrent` |
| 2026-11-29 | Round 1 ruler: log parent ids, panel phase timings, fixed replay; baseline run | numbers above; replay spread 1-24% except cut_small (first run 7.1 s, then 2.35-2.53) | worked | `output/perf-bench/r1-baseline.jsonl` (worktree, not committed), `branch:perf/cutdeck-loop` |

## Retry when

- export_frame batching: only if a batch could export several frames in one Adobe call (none known), or the per-call overhead grows well past 0.006 s. Frame equality: decoded pixels were identical across exports; only the PNG's XMP metadata changes, so the replay hashes pixels (`pixels_sha256`).
