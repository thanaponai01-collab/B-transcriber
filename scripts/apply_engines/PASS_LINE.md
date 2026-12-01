# Apply-engine bakeoff: pass line and stop rule

Written 2026-12-01 before any engine run (baseline and timing runs excepted).

## Inputs

- Long list: job 3826e209's 150 ms list, 1,407 cuts, 3,861.566 s removed, `cuts-1407.json`
  (from `runs/20261122-162003-rough-cut-crash-hw/18-cut_copy-C1.json`), on `Editing` (2 h, 4 V + 7 A lanes)
  in a copy of `20260130 RENAME template - Copy_1.prproj`.
- Layered timeline: `layered test`, the first 60 s of `Editing` plus a cover clip with linked audio,
  a speed-changed clip and a keyframed effect that a cut crosses, cut by the list's cuts in that minute.

## Engines (one function, `apply(engine, sequence, cuts, result)`)

- `clone`: today's `cut_copy` (clone razor, remove, move). The control.
- `extract`: copy, then per cut from last to first: set In/Out, Sequence > Extract.
- `addedit`: copy, then per cut edge: playhead, Sequence > Add Edit to All Tracks; then one batched
  remove of what lies in the cuts and one batched move left.

## Pass line (an engine passes only if all hold, on both inputs)

1. The saved .prproj, read by `cutdeck/prproj_reader.py`, holds the same copy as the control's: per lane,
   the same clips in order with equal media, start, end, source in/out (to 1 tick), disabled, speed, effects
   (match name, bypass, parameter values) and keyframes (times relative to the clip and values), and the
   same transitions and markers. The comparer must first fail on a planted one-frame In shift and a moved keyframe.
2. `timeline_transcript`'s `cuts_in_sound_count` on the copy equals the control's.
3. An offline mixdown of the copy (its saved clips through `cutdeck/audio_extract.py`) equals the control's
   sample for sample after the int16 write.
4. The pause ruler score is unchanged. It reads only the user's finished cuts and the stored transcripts, never
   the applied copy, so this holds for every engine by construction; reported, not run as a test.

## Stop rule (at each rung of 10, 100, 1,000 cuts)

Stop an engine at a rung when its seconds per cut exceed 3x the control's at the same rung **and** its
memory added per cut (Premiere private bytes, after minus before) is not under half the control's.
Stop at once on any frame that differs from the control at a rung (pass line 1 on that rung).

## Breaks the preflight must refuse by name (before any edit)

- a track untargeted, - sync lock off on a track, - a clip left selected.

## Amendment (2026-12-01, after the runs)

- The 2 h `Editing` footage had been deleted, so pass lines 2 and 3 could not run on it; the owner asked for a real project.
  The long input became `2026-11-29 22-31-35_Synced` (108 min, media online) with a fresh `aggressive` plan, 1,195 cuts.
- The layered input became a copy of the Short `tt` plus two Motion Scale keyframe pairs across cuts, 3 cuts. No speed
  clip (the Speed/Duration dialog route failed twice); no input had linked audio.
- On the layered input the control differs from Extract only in transitions it leaves behind; `check_plan.py` (the plan
  applied offline to the saved source) was added as a reference that does not depend on the control.
- The stop rule let both menu engines continue past 1,000 cuts (memory under half the control's); Add Edit was stopped
  on the full run when its memory reached the control's.
