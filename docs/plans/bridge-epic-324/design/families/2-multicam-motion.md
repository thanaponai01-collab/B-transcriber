# Slice 2: multicam and motion (plan, read-only)

Live table: reads-44312.json, 1,486 rows. No row in this slice has FACTS evidence of a Bridge run. PROVEN has none of them.

## Read-back routes (shared)
- Multicam angle: `prproj_reader` after `save_project`, field `video_tracks[i].clips[].camera` (1-based; file `Clip/SelectedTrackIndex`, 0-based, plus `Clip/IsMulticam`). UXP cannot read it. FACTS 700: the save lags a posted command, so re-save for up to 5 s.
- Keyframes and params: `pp.py read_timeline effects="params"` (keyframe count, values). Temporal and spatial interpolation: UXP has no getter for it (FACTS 221 says Point keyframes are ABSENT). Read it from the saved `.prproj` keyframe objects (reader support unverified; check first).
- Effect Controls toggles (filters, snap, softness, expanders): none. They are panel state, not saved. Screenshot only.

## Candidates
Focus: Timelines = `uif.window.Timelines` (bare form only; the `.0.0` forms did not move focus).

| id (context) | does | read-back | focus | tier |
|---|---|---|---|---|
| cmd.multicam.choosenocut.camera1..16 (global) "Select Camera N" | likely what Clip > Multi-Camera > [N] posts: sets the selected clip's angle | prproj `camera` | Timelines, with the multicam clip selected (`select_clips`) | allow-with-guard: the clip is selected and its `IsMulticam` is true (read from a save). Otherwise it does nothing. |
| cmd.multicam.choose.camera.1..16 (global) "Cut to Camera N" | the record-time cut. It may add an edit at the playhead. Unknown. | prproj `camera` plus clip count | Timelines or Program | allow-with-guard: playhead set and a scratch sequence. First run it alone and read the effect. |
| cmd.multicam.next.camera, previous.camera (global) | step the angle | prproj `camera` | Timelines | allow-with-guard: as choosenocut |
| cmd.multicam.page.first/last/next/previous (global) | page the multicam grid | none (view state) | Program | deny until a read exists: nothing to prove |
| cmd.multicam.toggle.multicam.view, transmit.gridview, outputmulticam, enable.auto.decimation, show.program (monitor) | monitor view | screenshot only | Program | deny for now: view state, low value |
| cmd.multicam.toggle.record (global) | multicam record on/off | none | Program | deny: starts a record mode, it can edit during playback |
| cmd.multicam.audio.follows.video, follows.nest.setting, selection.top.down, switch.camera.audio (global, source.monitor) | preference toggles | none (preference) | n/a | deny: changes persistent settings, no read |
| cmd.clip.multicam.toggle "Enable" (global) | multicam Enable on the selected clip | prproj `IsMulticam`/enable flag | Timelines, clip selected | allow-with-guard: selection; undo only after a read-back confirms a change |
| cmd.clip.multicam.flatten (global) | replaces the multicam clip with its current angle | prproj: the clip loses `IsMulticam` | Timelines | allow-with-guard: scratch only. Destructive, and one Undo may not fully restore it (compare ripple delete). |
| cmd.clip.create.multicam (global, "...") | opens the dialog | n/a | Project | deny: dialog, name ends in "..." |
| cmd.timeline.interpolation.* (timeline): bezier, bezier.auto, bezier.continuous, easein, easeout, hold, linear | sets the interpolation of selected keyframes in the timeline | saved keyframe interpolation (unverified) | Timelines, keyframes selected | allow-with-guard: needs a selected keyframe. Selecting a keyframe has no proven route, so this is blocked until there is one. |
| cmd.timeline.interpolation.delete "Keyframe Delete" | deletes the selected keyframes | `read_timeline effects=params` keyframe count | Timelines | allow-with-guard: scratch, count read before and after. Has a clean read-back, so it is the best motion candidate. |
| cmd.effectcontrols.interpolation.* (temporal 7, spatial 4) | the same, on Effect Controls keyframes | as above | Effect Controls (`uif.window.Effect Controls`) | allow-with-guard: as above. Keyframe selection is the missing piece. |
| cmd.effectcontrols.keyframes.clearall | clears every keyframe of the clip | keyframe count / `read_timeline` | Effect Controls | allow-with-guard: scratch. Destructive, so Undo needs a read-back. |
| cmd.effectcontrols.delete.all.effects "Remove Attributes..." | dialog | n/a | n/a | deny: dialog |
| cmd.effectcontrols.fadeshapetype.cosine/.log | audio transition Fade Shape | FACTS 370: Fade Shape reads in the panel only; saved file unchecked | Effect Controls, transition selected | allow-with-guard: needs an audio transition selected |
| cmd.effectcontrols.effects.enabled, opacity.blend.difference/normal | toggle effects / blend | `read_timeline effects=params` Opacity [2] | Effect Controls | allow-with-guard: `.blend.normal` / `.difference` read Opacity [1]/[2] (FACTS 246) |
| filter.*, snap.*, softness.*, toggle.snapping, txalign.*, expanders, pin.to.clip, rename, save.preset, loop.audio, audio.sample.mode, toggletimerulernumbers | panel view/state, dialogs, text align | none, or screenshot | Effect Controls | deny except txalign (the saved Text arb data may show it): no read-back, and rename and save.preset open dialogs. |

## Can multicam_cut move to the Bridge?
Partly. Add Edit to All Tracks is already native (FACTS 444, 3 cuts read back 2/1/2). Only the camera post is still a menu post. It was needed because the menu items appear only for a selected multicam clip with its timeline focused. Through `cmd.run` there is no menu list to scan. The Bridge call is `cmd.multicam.choosenocut.cameraN` (to be proven equal to the menu item), which removes the 0.4 s sleep, the `menu.items()` scan and the "is camera N offered" check.

It still needs:
1. `select_clips` of the segment (UXP, kept).
2. Focus: `open_sequence`, or `uif.window.Timelines` (careful: bare Timelines can switch the active sequence).
3. A guard that replaces the `menu.items()` check: read `IsMulticam` and the camera count from a save before the run.
4. The existing save loop (up to 5 s) as the read-back. The Bridge replies "dispatched" only.

## First proof batch (7 ids, scratch `FT mc edit` copy)
1. cmd.multicam.choosenocut.camera1
2. cmd.multicam.choosenocut.camera2
3. cmd.multicam.choose.camera.2 (check whether it adds an edit)
4. cmd.multicam.next.camera
5. cmd.multicam.previous.camera
6. cmd.clip.multicam.toggle
7. cmd.timeline.interpolation.delete (after `set_param at_ticks` makes 2 keyframes)

Each: `select_clips`, focus, `cmd.run`, save, read `camera` or the keyframe count, then compare with the menu route (FACTS 444 goldens). Undo only after the read-back shows a change. Defer interpolation.* until keyframe selection and a saved-interpolation reader are proven.
