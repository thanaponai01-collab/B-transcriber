# Premiere control map: what an agent can do in Premiere, and through which route

Goal: an agent drives Premiere through the CutDeck helper (`python pp.py <command>`) the way
a person does by hand. This file lists every kind of control, the route that reaches it, the
tool, and how far it is proven. API behaviour stays in [PREMIERE_FACTS.md](PREMIERE_FACTS.md);
this file is the map. Last full pass: 2026-11-21, Premiere 27.0.0.

**Status:** **LIVE** proven in real Premiere · **FAKE** built and tested only on
`tests/fakes/premiere.cjs` (rules from PREMIERE_FACTS, `tests/cutdeck_control.test.cjs`), not yet
run live · **BUILT** built, no test and no live run yet · **GAP** no CutDeck tool yet; the route
is named.

## Routes

Every route has one way in: `python pp.py <command>` (or `Backend().premiere(command, args)`
in a script) asks the helper, and the helper runs the command from the one
table `cutdeck/driver_commands.py`. Panel commands go on to the CutDeck panel; the menu, keyboard and
window-pixel commands run in the helper itself, which reaches the panel through
the same table when it needs a sequence opened or read.

| Route | Reaches | Limits |
|---|---|---|
| **UXP panel API** (CutDeck panel, `features/driver.js` + `timeline/control.js`) | Everything in `reference/adobe/api/premierepro.txt`: project, bins, sequences, tracks, clips, effects, keyframes, markers, export | Third-party allow-list: no razor (until 27.1), link/unlink, track targeting, nesting of a selection, undo, panel focus, Essential Graphics text in place (`MogrtText` reads AE-template text, its write blanks the layer on 27.0), masks |
| **Native Control Surface plugin** (CutDeck Bridge, `tools/native-cutdeck/`, C++; client `cutdeck/native_bridge.py`) | Premiere's whole command table (1,417 commands in 19 contexts on 26.5.2), plus the Control Surface mixer, Lumetri, transport and marker suites, as JSON lines over a local named pipe | Installed and run live on 27.0 (2026-12-03, PREMIERE_FACTS "Bridge ..." rows): command list (1,486), Add Edit and Undo by command, mixer mute and fader (applied one tick later), Lumetri on the clip the Lumetri panel is bound to (select it first), transport. Each call takes about one ~10 ms tick and needs no foreground or input. The marker suite does not see sequence markers. Its `pp.py` commands are `native_list_commands`, `native_command`, `native_mixer`, `native_lumetri` and `native_transport` (`cutdeck/commands/native.py`), each with a LIVE route proof row (2026-12-03). Commands follow panel focus and report no success. `menu_command` and `key_command` send the items and ids with a proof that routes (`cutdeck/native_registry.py`, proofs in `docs/research/native-proofs.json`; `pp.py help native_command` lists them) through it when called with focus timeline or null (`route: native` in the reply), after `open_sequence` focuses the timeline the proof ran in, with Premiere left in the background (issue 324 B4), and fall back to the menu or key when the Bridge is not loaded. Edit > Undo stays on the menu. |
| **Transmit plugin** (`tools/native-transmit/CutDeckTransmit.prm`, C++; read by `cutdeck/transmit_reader.py`) | The Program Monitor's frame at the playhead, from shared memory, in about 2 ms; every playback frame | Read-only. Installed in `Program Files` (admin) and ticked under Preferences > Playback; pushes only while Premiere is in front unless "Disable video output when in the background" is off (off on this machine since 2026-12-03); no `pp` command uses it: `export_frame` from memory was no faster (PREMIERE_FACTS) (PREMIERE_FACTS "Transmit plugin") |
| **Menu bar** (`cutdeck/menu.py`, `premiere_list_menu`, `premiere_menu_command`) | All 478 items of the Win32 menu bar (303 runnable): Undo/Redo, Add Edit, Lift, Extract, Link/Unlink, Group, Ripple Delete, Frame Hold, Scale to Frame Size, Enable, ... | Timeline items act on the focused panel; CutDeck focuses the named timeline by opening it (`open_sequence`; Window > Timelines goes stale, PREMIERE_FACTS). Items that open a dialog, and quit/close/open/import/export/save-as items, are never run. The enabled flag can be stale |
| **Keyboard shortcuts** (`cutdeck/keys.py`, `premiere_list_key_commands`, `premiere_key_command`; the user's active `.kys`) | 459 bound commands (334 pressable), including ones with no menu item (transport, track targeting toggles) | Takes over the keyboard for about a second. Ctrl+Z and Ctrl+Alt bindings work (re-run 2026-11-30, after the 2026-11-27 Shift fix); punctuation keys are mapped with the US layout whatever layout is on |
| **Pixels** (`cutdeck/screenshot.py`, `Exporter.exportSequenceFrame`) | What Premiere draws: panels, Effect Controls, Program Monitor; a rendered sequence frame | Read-only. Premiere's own UI is invisible to UI Automation |
| **Premiere UI** (`cutdeck/premiere_ui.py`: dialogs, mouse and typing, approved by the user 2026-11-21) | Speed/Duration and Paste Attributes dialogs; typing into a text layer in the Program Monitor | Takes the mouse and keyboard for seconds. Each step is gated on what is in front and read back from pixels; a failure presses nothing more |
| **Saved project** (`cutdeck/prproj_reader.py`, `cutdeck/prproj_compile.py`) | Reads Source Text, fonts, colours, Motion, frame holds, track mute, clip disable; compiles full sequences offline onto a seed sequence for `import_sequences` | Reads/compiles from the last save on disk (or pass `save: true` in `premiere_compile_sequence`) |
| Premiere's built-in MCP server / `hSLScripting` | Adobe's first-party tool surface | **Off limits**: hidden behind a flag and first-party only. Don't force flags or pose as first-party (PREMIERE_FACTS rows 224-225) |

## One route per action

When several routes reach the same action, agents use this one:

| Action | Use | Not |
|---|---|---|
| Razor / Add Edit at the playhead | `premiere_native_command` `cmd.sequence.razorateditline` (`.all` for all tracks), focus null, after `premiere_open_sequence` (the timeline must have focus; same effect as the menu item, PREMIERE_FACTS "Bridge `cmd.run` against the menu route's goldens"). If the bridge is not loaded: `premiere_menu_command` "Sequence > Add Edit" (or "... to All Tracks") | the shortcut key |
| Undo / redo | `premiere_menu_command` path "Edit > Undo" / "Edit > Redo", focus null, posted from the menu, and only after a read-back shows a change (an Undo with nothing to undo in the active project rolled back another open project, PREMIERE_FACTS "Undo after a command that did nothing"). Native Undo (`cmd.edit.undo`) runs only as `premiere_native_undo` with the `undo_receipt` of a native write (`add_video_track`, `delete_empty_tracks`), once, with one project open; `premiere_native_command` refuses it (`denied`, class history); Redo through the Bridge did nothing in the replay case | the shortcut key (works since 2026-11-30, but needs focus and the foreground) |
| Ripple delete of a selection | `premiere_edit_clips` remove `ripple: true` by clip id | the menu or key, which act on whatever is selected |
| Cut frame ranges out of a sequence | `premiere_cut_copy` (Rough Cut engine: copy, then trim per item, no playhead or focus). Alternate engine, proved equal 2026-12-01 (PREMIERE_FACTS "Apply engine: In/Out + Extract"): copy, then per cut from last to first `set_in_out` (Out exclusive) and Sequence > Extract posted with the timeline focused once; 15-23x slower, about a quarter of the memory, and it keeps transitions on their clips, which `cut_copy` leaves behind | a run of Add Edits (bakeoff 2026-12-01: 30-50x slower, no memory saved) |
| Ripple trim, roll, slip, slide; lift / extract of a range that crosses an edit | one `premiere_edit_clips` call (an extract with a whole clip inside the range: two calls, the remove first) (recipes in [research/timeline-verb-matrix-2026-11-27.md](research/timeline-verb-matrix-2026-11-27.md); same read and one Undo as the key or menu, live 2026-11-27, on one V+A track pair; on a layered timeline list every track's clips, covers too) | W/Q, Trim Edit nudges, slip/slide keys, Sequence > Lift / Extract |
| Build a new sequence from a cut list / template (clips, overlays, masks, effects already in the saved `.prproj`) | `premiere_compile_sequence` (offline `.prproj` compiler + one `import_sequences` call; keeps masks/Lumetri/Graphics, zero live UI steps) | `premiere_build_sequence` at scale (use `build_sequence` only when importing new files on the fly or running `into: true` block steps) |

## What Premiere 27.0 lets a third-party panel call

A static read of the 27.0.0 executable found its stored third-party allow-list (PREMIERE_FACTS row "Third-party allow-list, Premiere 27.0.0"). Native `SequenceEditor` has razor, razor-all-tracks, lift, extract and append-track actions, but the allow-list gives third-party panels only add-items and remove-items. So razor, lift, extract and adding an empty track stay out of UXP on 27.0 until Adobe opens them (razor is announced for 27.1). The allow-list shows no hidden extra members beyond the typings.

## Control by task

| Task | Tool | Route | Status |
|---|---|---|---|
| See the whole Premiere window | `premiere_screenshot` | Pixels | LIVE 2026-11-21 (2576x1408, whole window drawn) |
| See a rendered frame | `premiere_export_frame` | UXP `exportSequenceFrame` | LIVE 2026-11-21 |
| See a sequence frame as pixels, from memory when Premiere pushes one for the seek, else `export_frame` | `cutdeck.program_frame.read_frame(pp.call, sequence, ticks)` (Python; the read itself is `cutdeck.transmit_reader`) | Transmit plugin + UXP `set_playhead` | LIVE 2026-12-03 (32 of 32 equal to `export_frame`; from memory p50 38.5 ms vs 115.6 ms) |
| List sequences, bins, media | `premiere_list_project` | UXP | LIVE 2026-11-21 |
| Read the timeline (tracks, clips, ids, marks, playhead, markers, effect chains, param values; filter by track and time span) | `premiere_read_timeline` | UXP | LIVE 2026-11-21 |
| Hear the timeline: what is said where, cuts that land in sound, speech the engine dropped (from each source's one transcript, no re-listening) | `premiere_timeline_transcript` | UXP read + helper | LIVE 2026-11-22 |
| Cut words out (each cut in the pause; read back) | `premiere_cut_words` | helper + `cut_copy` | LIVE 2026-11-22 |
| Clean speech on a copy: cut fillers, repeats, restarts in their pauses; mark what needs a call (`apply: false` lists it all with context) | `premiere_clean_speech` | helper + `cut_copy` + `add_markers` | dry run LIVE 2026-11-25; apply LIVE 2026-11-26 |
| Plan a Short by its words (piece edges in the source's pauses; items for build) | `premiere_plan_pieces` | helper | LIVE 2026-11-22 |
| Keep only these phrases on a copy, every track kept (a Short from a synced rough cut) | `premiere_keep_words` | helper + `cut_copy` | LIVE 2026-11-22 |
| A range of a sequence as its own sequence, every track and effect (Make Subsequence) | `premiere_make_subsequence` | UXP | LIVE 2026-11-24 |
| Copy several pieces of one sequence into another, in play order (a Short from yt, hook pieces into a draft, a pool from a split): into an existing sequence in place, or a new copy of a 9:16 template; every track, effect and Graphic kept, fixed cost whatever the piece count, never piece by piece | `premiere_paste_pieces` | helper: `make_subsequence` + `cut_copy` + `arrange` (4 steps) + one `paste_from` + `remove_piece`, saves before and after | LIVE 2026-11-26 |
| Make a new empty project (scratch work the user asked for) | `premiere_create_project` | UXP `Project.createProject` | LIVE 2026-11-26 |
| Take a range of one sequence (split, backup pool, YT cut) into another at a time, every track and effect kept, overwriting (a third paste into one target needs `per_piece_reason`) | `premiere_paste_from` | helper: `make_subsequence` + menu Copy/Paste + `build_sequence` into + `remove_piece` | LIVE 2026-11-24 |
| Reorder pieces of a sequence on a copy, every track and effect kept (blocks in play order) | `premiere_arrange` | helper: `duplicate_sequence` + `build_sequence` into | LIVE 2026-11-24 |
| Delete a piece sequence `paste_from` kept (name ends ` (CutDeck piece)`) | `premiere_remove_piece` | UXP | LIVE 2026-11-24 |
| Hand over an HKS draft: save, gates on the save by GUID, do-confirm answers, Drafts copy, signed record | `premiere_hks_handover` | UXP `save_project` + helper (saved `.prproj`) | LIVE 2026-11-26 |
| Every sequence's HKS gate status from the helper's records (pass, fail, ungated; `mark_baseline` at day set-up) | `premiere_hks_status` | UXP `list_project` + helper | LIVE 2026-11-26 |
| Active sequence summary | `premiere_read_sequence` | UXP | LIVE |
| Open / switch sequence | `premiere_open_sequence` | UXP | LIVE 2026-11-21 |
| Delete rough-cut copies (CutDeck > Rough Cuts only, never the active one) | `premiere_remove_rough_cuts` | UXP `FolderItem.createRemoveItemAction` | LIVE 2026-11-22 |
| Delete sequences by name from any bin (temp grabs, donors, imported copies; never the active one) | `premiere_remove_sequences` | UXP `ProjectItem.getParentBin` + `FolderItem.createRemoveItemAction` | LIVE 2026-11-29 |
| Playhead | `premiere_set_playhead` | UXP | LIVE 2026-11-21 |
| In/Out marks | `premiere_set_in_out` | UXP | LIVE 2026-11-21 |
| Select clips | `premiere_select_clips` | UXP `setSelection` | LIVE 2026-11-21 |
| Move, trim head/tail, enable/disable, rename, remove (ripple or not) | `premiere_edit_clips` | UXP | LIVE 2026-11-21 (ripple: video and audio in one action, else it shifts twice) |
| Place media / nest a sequence, overwrite or insert | `premiere_place_media` | UXP | LIVE 2026-11-21 (nest across frame size/rate placed nothing: now an error) |
| Import files | `premiere_import_files` | UXP | LIVE 2026-11-21 |
| Import sequences (by GUID) from a saved `.prproj`; a donor copy from `python -m cutdeck.prproj_donor` | `premiere_import_sequences` | UXP `Project.importSequences` | LIVE 2026-11-23 (a patched Motion Scale read back; issue #130) |
| Effects catalogue | `premiere_list_effects` | UXP | LIVE 2026-11-21 |
| Add a video/audio effect | `premiere_add_effect` | UXP | LIVE 2026-11-21 |
| Set any effect parameter or keyframe | `premiere_set_param` | UXP | LIVE 2026-11-21 |
| Add a video transition (head-only on a clip touching another: `single_sided` + `alignment` 0) | `premiere_add_transition` | UXP | LIVE 2026-11-21; single-sided 2026-11-29 |
| Change a video transition already on a clip (duration, alignment, single-sided, or swap the kind; its own settings reset) | `premiere_set_transition` | UXP | LIVE 2026-11-29 |
| Change a transition as a copy of the sequence (keeps its own settings) | patched donor + `premiere_import_sequences` | UXP | LIVE 2026-11-29 |
| Add the default audio or video transition at the edit nearest the playhead, or on every edge of the selected clips | `premiere_menu_command` `Sequence > Apply Audio Transition` / `Apply Video Transition`, `focus: null` after `premiere_open_sequence` | menu (no input) | LIVE-MODELLED 2026-11-29 |
| Add the default transitions on every edge of the selected clips (needs a selection) | `premiere_menu_command` `Sequence > Apply Default Transitions to Selection`, `focus: null` | menu (no input) | LIVE-MODELLED 2026-11-29 |
| Read the transitions on a track | `premiere_read_timeline` (count only: UXP returns null items) and the saved `.prproj` (`cutdeck/prproj_reader.py`: kind, times, `cut_at`, own settings) | UXP + save | LIVE 2026-11-29 |
| Set a transition's own settings in place (a number, dropdown or checkbox row in Effect Controls, transition selected) | `premiere_set_transition_setting` (track, at_ticks, setting label, value: a number, the option's name, or true/false); UXP has no handle to a transition (FACTS "getTrackItems(TRANSITION) entries") | Premiere UI | LIVE-MODELLED 2026-11-29 |
| Remove markers / add markers | `premiere_remove_markers` / `premiere_add_markers` | UXP | LIVE 2026-11-21 |
| Save | `premiere_save_project` | UXP | LIVE 2026-11-21 |
| New sequence from a preset; copy-and-cut; build a sequence | `premiere_create_sequence`, `_cut_copy`, `_build_sequence` | UXP | LIVE |
| Rough cut (silence off a range, on a copy; presets in `cutdeck/rough_cut_presets.yaml`; skill `rough-cut`) | `premiere_rough_cut` (one call; `apply: false` plans, then `_apply_cuts`) | UXP + helper job | LIVE 2026-12-01 |
| Export | `premiere_export_sequence` | UXP | LIVE (agents never export on their own: user rule) |
| Razor / Add Edit (at the playhead) | `premiere_menu_command` "Sequence > Add Edit" / "... to All Tracks" | Menu | LIVE 2026-11-21 |
| Link / unlink, group | `premiere_menu_command` "Clip > Link"/"Clip > Unlink", "Clip > Group" | Menu | LIVE 2026-11-21 (link/unlink); group LIVE 2026-11-30 (saved project read-back; UXP sees no group) |
| Ripple delete (selection) | `premiere_menu_command` "Edit > Ripple Delete" or `premiere_key_command` cmd.edit.rippledelete | Keys LIVE 2026-11-21 (Shift+Delete) | LIVE |
| Lift / extract (In/Out) | `premiere_menu_command` "Sequence > Lift" / "Sequence > Extract" | Menu | LIVE 2026-11-21 (In/Out 1-2 s: Lift left a gap on V1+A1, Extract rippled both; one Undo each restored); LIVE 2026-12-01 as a whole cut list (1,195 cuts on a 108-min synced timeline, saved copy equal to `cut_copy`; PREMIERE_FACTS "Apply engine: In/Out + Extract") |
| Ripple trim to playhead, slip/slide by frames | `premiere_key_command` cmd.sequence.rippletrim*, cmd.timeline.slip.*, cmd.timeline.slide.* | Keys | ripple trim LIVE 2026-11-21 (W at 4 s cut V1+A1 to end at 4 s; Undo restored; W went out as Shift+W until 2026-11-27, so re-run; W unshifted ripple-trimmed live 2026-11-27); slip (Ctrl+Alt+←/→) and slide (Alt+, / Alt+.) by frame on the selected clip LIVE 2026-11-25 |
| Freeze a frame from the playhead (still person for a J/L hold) | `premiere_menu_command` "Clip > Video Options > Add Frame Hold" (clip selected with `premiere_select_clips`, playhead set) | Menu | LIVE 2026-11-25 (no ripple; Insert Frame Hold Segment ripples all tracks) |
| Roll an edit by frames | `premiere_menu_command` "Sequence > Trim Edit" + `premiere_key_command` cmd.sequence.trimforward / trimbackward | Menu + Keys | LIVE 2026-11-25 (only tracks with an edit there; one Undo per frame) |
| Slip, slide, roll, ripple trim, ripple extend, lift/extract across an edit, J/L split edit, audio fade | `premiere_edit_clips` (several ops per clip in one call, one Undo); `premiere_set_param` Volume keyframes | UXP | LIVE 2026-11-25; one-call composites matched the key/menu routes 2026-11-27 ([matrix](research/timeline-verb-matrix-2026-11-27.md)) |
| Extend/ripple an edit to the playhead | keys Shift+Q/W, Q/W | Keys | LIVE 2026-11-30. CATCH (layered, re-run 2026-11-30): Q/W remove the range on every track and cut through covers or body; Shift+Q/W move each targeted track's nearest edit, a cover's audio included; on layered timelines use `edit_clips` |
| Close Gap (menu) | none | Menu | did nothing 2026-11-25; use `premiere_edit_clips` |
| Match Frame (source frame of the clip under the playhead) | `premiere_menu_command` "Sequence > Match Frame" | Menu | LIVE 2026-11-25 (Source monitor at the exact frame, clip range marked) |
| Three-point overwrite / insert from the Source monitor | `premiere_key_command` cmd.clip.overlay (.) / cmd.clip.insert (,) | Keys | overwrite LIVE 2026-11-25; source In/Out by key (I/O, focus source) LIVE 2026-11-30 |
| Paste Insert, labels, range markers, Mark Clip, volume ±1 dB, next/prev edit | menu Edit > Paste Insert, Edit > Label > *, Markers > *, keys ] [ and Shift+↓/↑ | Menu + Keys | LIVE 2026-11-25 (PREMIERE_FACTS) |
| Track lock | key cmd.timeline.togglelockvideotracks | Keys | LIVE 2026-11-30 (Add Edit skipped the locked V1; pressed again unlocks). CATCH: UXP can't read locks; whether UXP edits ignore them is unproven |
| Add an empty video track | `premiere_add_video_track` | Native (CutDeck Bridge) + UXP read-back | LIVE 2026-12-03 |
| Delete every empty track | `premiere_delete_empty_tracks` | Native (CutDeck Bridge) + UXP read-back | LIVE 2026-12-03 |
| Track targeting toggles | `premiere_key_command` cmd.tlnav.toggle.all.target.video/audio | Keys | LIVE 2026-11-25 (untargeted video: Add Edit cut A1 only); no UXP getter, check with `premiere_screenshot` |
| Undo / redo | `premiere_menu_command` "Edit > Undo" / "Edit > Redo" (focus null) | Menu | LIVE 2026-11-21 (Ctrl+Z as keys also works, 2026-11-30) |
| Speed / duration, reverse, ripple | `premiere_set_speed` | Premiere UI: fills the Clip > Speed/Duration... dialog | LIVE 2026-11-21 (200%, 50% + reverse, back to 100%; Undo restores) |
| Copy one clip's effects onto many (Paste Attributes) | `premiere_paste_attributes` | Premiere UI: Edit > Copy, then fills Edit > Paste Attributes... | LIVE 2026-11-22, also through MCP (744 clips in 24 s; one Undo reverts; a clip that already has the effect gets it twice) |
| Nest a selection | none | dialogs, same route as Speed/Duration | GAP |
| Subclip of a media file (range in the file's time, hard boundaries, video/audio only) | `premiere_make_subclip` | UXP `createSubClipAction` + save read-back (`prproj_reader.subclips`) | LIVE 2026-11-30 |
| Multicam source sequence from camera files, synced by audio (and an edit sequence holding it) | `premiere_create_multicam` | import (selects the files) + Premiere UI: fills Clip > Create Multi-Camera Source Sequence... + UXP rename, `createSequenceFromMedia` + save read-back | LIVE 2026-11-30 (imports the files again: one more project item per camera) |
| Switch multicam angles at given times | `premiere_multicam_cut` | Menu: Sequence > Add Edit to All Tracks, Clip > Multi-Camera > [N] + UXP select + save read-back | LIVE 2026-11-30 (refuses a cut through any other clip) |
| Place a text Graphic with your own text (Thai too), from any .mogrt | `premiere_place_text` | Helper bakes the text into a copy of the template (`definition.json`, and the Source Text in `project.prgraphic` for Premiere-made templates), UXP `insertMogrtFromPath` | LIVE 2026-11-21 (Thai into Premiere's Basic Title and an AE template); LIVE 2026-11-27 on the user's 4-layer CFD template |
| Read MOGRT text | `premiere_read_timeline` (`params: true`: `{text, font, size}`) | UXP `MogrtText` | After Effects templates; Premiere-made text reads null in UXP, read it from the saved `.prproj` (`prproj_reader`) |
| Edit the text of a Graphic already on the timeline | `premiere_edit_text` | Premiere UI: double-click in the Program Monitor, type (UXP `MogrtText` write is BROKEN) | LIVE 2026-11-21 on a one-line Premiere-made text; AE-template text still via `place_text` |
| Style a new text Graphic: size, fill, stroke, stroke type, tracking, tsume, caps, super/subscript, faux bold/italic, underline, alignment, leading, shadow, background, mask, right-to-left | `premiere_place_text` `styles` | Helper re-encodes the Source Text blob in the template copy (`cutdeck/text_document.py`), UXP `insertMogrtFromPath` | LIVE 2026-11-27 (fill, stroke, width, size, italic, underline, shadow off: frame + saved project read-back). Premiere-made templates only; font, gradients and extra strokes/shadows: GAP |
| Move, scale, rotate, fade one text layer of a Graphic; Vector Motion, Wiggle | `premiere_set_param` (one `AE.ADBE Text` component per layer, plus Vector Motion and Wiggle; read the chain with `premiere_read_timeline` `effects: "params"`), `at_ticks` for keyframes | UXP | LIVE 2026-11-27 (each value read back, frame changed) |
| Masks, Lumetri (onto another sequence) | `python -m cutdeck.prproj_donor --effect` (copy the effect from a clip that has it), `premiere_import_sequences`, then `premiere_select_clips` + `premiere_menu_command` Edit > Copy / Edit > Paste (`premiere_set_playhead` first) | Offline .prproj + UXP import + Menu | LIVE 2026-11-23 (masked blur box and Lumetri params read back on the target; issue #130). Inside one sequence: clone. Editing a mask's shape: GAP |
| Playback, playhead moves | `premiere_key_command` cmd.transport.* (focus program) | Keys | LIVE 2026-11-21 (End) |
| Subtitles from an .srt as styled, editable Graphics (captions + Upgrade Caption to Graphic) | `premiere_srt_subtitles` | UXP import + Premiere UI drag and dialog + menu + UXP build | LIVE 2026-11-22 (4 cues in 13 s, frame-exact, the user's Style and place) |
| Other caption editing | none | UI only | GAP |
| Panels, workspaces, dialogs | none | Pixels + keys | GAP |

## Routes that create, rename or label a draft (HKS gates)

Each route is covered by the helper's record keyed by GUID and cut hash (`cutdeck/hks_gate_store.py`).

| Action | Routes | How the gate status sees it |
|---|---|---|
| Create a sequence | `create_sequence`, `create_multicam` (its `edit_sequence`, and the multicam source), `duplicate_sequence`, `cut_copy`, `build_sequence`, `make_subsequence`, `import_sequences`, `apply_cuts`, `arrange`, `keep_words`, `cut_words`, `clean_speech`, `paste_from`, `paste_pieces`, `srt_subtitles`; panel Rough Cut and Sync buttons; the user's right-click Duplicate, File > New; `menu_command` Sequence > Duplicate (not refused by `menu.py`) | A new GUID: ungated, and `new` after a day baseline, by any route |
| Rename a sequence | No CutDeck command; the user's F2 or Project panel; the clone-then-rename inside `duplicate_sequence` / `make_subsequence` | No effect: the key is the GUID (live: UXP id equals the saved ObjectUID, 13 of 13) |
| Label a clip | `menu_command` Edit > Label > *; panel code copying labels (`adjustmentLayer.js`, `nativeSync.js`); by hand | The label is in the cut hash: ungated until the next handover (live: label 1 to 8 on one clip) |
| Label a sequence's project item | by hand (Project panel); `ProjectItem.createSetColorLabelAction` (no command) | No effect: identity is the GUID |
| Add or remove a marker | `add_markers`, `remove_markers`, `clean_speech`, menu Markers > *, by hand | Not in the cut hash: markers change no gate value |

## Next steps, in order

1. **Done 2026-11-21:** every tool ran live on scratch sequences (PREMIERE_FACTS *General control live pass*).
2. **Done 2026-11-21:** the menu and keyboard routes (PREMIERE_FACTS *Menu and keyboard routes*).
3. Native plugin (CutDeck Bridge, `tools/native-cutdeck/`): installed and gated live 2026-12-03 (PREMIERE_FACTS). `pp.py` commands on it (`native_*`) run live with route proof rows 2026-12-03; the same day every menu/key replay case was re-driven through it (PREMIERE_FACTS "Bridge `cmd.run` against the menu route's goldens").
4. **Done 2026-11-21:** `MogrtText` probed on 27.0 (reads AE text; write BROKEN). Text goes in through `place_text` (baked template).

## Generated command table

<!-- BEGIN GENERATED: COMMAND_TABLE -->
| Command | Hint | Declared Routes | Transitive Routes | Proof |
|---|---|---|---|---|
| `read_sequence` | read | uxp | uxp | LIVE 2026-11-21 (27.0.0) |
| `read_audio_range` | read | uxp | uxp | LIVE 2026-10-06 (26.5) |
| `apply_cuts` | write | uxp | uxp | LIVE 2026-09-24 (26.5) |
| `add_markers` | write | uxp | uxp | LIVE 2026-11-22 (27.0.0) |
| `run_probe` | read | uxp | uxp | LIVE 2026-11-21 (27.0.0) |
| `inspect_selection` | read | uxp | uxp | LIVE 2026-11-22 (27.0.0) |
| `build_sequence` | write | uxp | uxp | LIVE 2026-11-22 (27.0.0) |
| `reload_panel` | write | uxp | uxp | LIVE 2026-11-22 (27.0.0) |
| `cut_copy` | write | uxp | uxp | LIVE 2026-11-22 (27.0.0) |
| `create_sequence` | write | uxp | uxp | LIVE 2026-11-21 (27.0.0) |
| `duplicate_sequence` | write | uxp | uxp | LIVE 2026-11-23 (27.0.0) |
| `export_sequence` | write | uxp | uxp | LIVE 2026-11-25 (27.0.0) |
| `read_timeline` | read | uxp | uxp | LIVE 2026-11-21 (27.0.0) |
| `list_project` | read | uxp | uxp | LIVE 2026-11-21 (27.0.0) |
| `open_sequence` | write | uxp | uxp | LIVE 2026-11-22 (27.0.0) |
| `remove_rough_cuts` | destructive | uxp | uxp | LIVE 2026-11-22 (27.0.0) |
| `remove_sequences` | destructive | uxp | uxp | LIVE 2026-11-29 (27.0.0) |
| `set_playhead` | write | uxp | uxp | LIVE 2026-11-21 (27.0.0) |
| `set_in_out` | write | uxp | uxp | LIVE 2026-11-21 (27.0.0) |
| `make_subsequence` | write | uxp | uxp | LIVE 2026-11-24 (27.0.0) |
| `remove_piece` | destructive | uxp | uxp | LIVE 2026-11-24 (27.0.0) |
| `select_clips` | write | uxp | uxp | LIVE 2026-11-21 (27.0.0) |
| `edit_clips` | destructive | uxp | uxp | LIVE 2026-11-21 (27.0.0) |
| `place_media` | write | uxp | uxp | LIVE 2026-11-22 (27.0.0) |
| `place_text` | write | uxp | uxp | LIVE 2026-11-21 (27.0.0) |
| `list_effects` | read | uxp | uxp | LIVE 2026-11-22 (27.0.0) |
| `add_effect` | write | uxp | uxp | LIVE 2026-11-22 (27.0.0) |
| `set_param` | write | uxp | uxp | LIVE 2026-11-22 (27.0.0) |
| `add_transition` | write | uxp | uxp | LIVE 2026-11-29 (27.0.0) |
| `set_transition` | write | uxp | uxp | LIVE 2026-11-29 (27.0.0) |
| `remove_markers` | write | uxp | uxp | LIVE 2026-11-22 (27.0.0) |
| `import_files` | write | uxp | uxp | LIVE 2026-11-25 (27.0.0) |
| `add_subclip` | write | uxp | uxp | LIVE 2026-11-30 (27.0.0) |
| `finish_multicam` | write | uxp | uxp | LIVE 2026-11-30 (27.0.0) |
| `make_subclip` | write | uxp | uxp | LIVE 2026-11-30 (27.0.0) |
| `import_sequences` | write | uxp | uxp | LIVE 2026-11-23 (27.0.0) |
| `create_project` | write | uxp | uxp | LIVE 2026-11-26 (27.0.0) |
| `save_project` | write | uxp | uxp | LIVE 2026-11-23 (27.0.0) |
| `export_frame` | read | uxp | uxp | LIVE 2026-11-30 (27.0.0.88) |
| `rough_cut` | write | uxp | uxp | LIVE 2026-12-01 (27.0.0.88) |
| `timeline_transcript` | read | uxp | uxp | LIVE 2026-11-22 (27.0.0) |
| `cut_words` | write | uxp | uxp | LIVE 2026-11-22 (27.0.0) |
| `clean_speech` | write | uxp | uxp | LIVE 2026-11-26 (27.0.0) |
| `plan_pieces` | read | uxp | uxp | LIVE 2026-11-29 (27.0.0) |
| `paste_from` | write | uxp, menu, native | uxp, menu, native, keys | LIVE 2026-12-03 (27.0.0.88) |
| `paste_pieces` | write | uxp, menu | uxp, menu, keys, native | LIVE 2026-11-26 (27.0.0) |
| `arrange` | write | uxp | uxp | LIVE 2026-11-24 (27.0.0) |
| `keep_words` | write | uxp | uxp | LIVE 2026-11-22 (27.0.0) |
| `screenshot` | read | pixels | pixels | LIVE 2026-11-22 (27.0.0) |
| `list_key_commands` | read | keys | keys | LIVE 2026-11-21 (27.0.0) |
| `key_command` | destructive | keys, menu, native, uxp | keys, menu, native, uxp | LIVE 2026-12-03 (27.0.0) |
| `list_menu` | read | menu | menu | LIVE 2026-11-21 (27.0.0) |
| `set_speed` | destructive | premiere_ui, menu, uxp | premiere_ui, menu, uxp | LIVE 2026-12-03 (27.0.0.88) |
| `set_transition_setting` | destructive | premiere_ui, uxp | premiere_ui, uxp | LIVE 2026-11-29 (27.0.0.88) |
| `create_multicam` | write | premiere_ui, keys, menu, uxp | premiere_ui, keys, menu, uxp | LIVE 2026-11-30 (27.0.0) |
| `multicam_cut` | destructive | menu, native, uxp | menu, native, uxp, keys | LIVE 2026-12-03 (27.0.0.88) |
| `paste_attributes` | destructive | premiere_ui, menu, native, uxp | premiere_ui, menu, native, uxp, keys | LIVE 2026-12-03 (27.0.0.88) |
| `edit_text` | destructive | premiere_ui, uxp | premiere_ui, uxp | LIVE 2026-11-30 (27.0.0) |
| `srt_subtitles` | destructive | premiere_ui, menu, uxp | premiere_ui, menu, uxp, keys, native | LIVE 2026-12-03 (27.0.0.88) |
| `menu_command` | destructive | menu, keys, native, uxp | menu, keys, native, uxp | LIVE 2026-12-03 (27.0.0) |
| `native_list_commands` | read | native | native | LIVE 2026-12-03 (27.0.0) |
| `native_command` | destructive | native, menu, keys, uxp | native, menu, keys, uxp | LIVE 2026-12-03 (27.0.0) |
| `native_mixer` | write | native | native | LIVE 2026-12-03 (27.0.0) |
| `native_lumetri` | write | native | native | LIVE 2026-12-03 (27.0.0) |
| `native_transport` | write | native | native | LIVE 2026-12-03 (27.0.0) |
| `add_video_track` | write | native, uxp, menu | native, uxp, menu | LIVE 2026-12-03 (27.0.0) |
| `delete_empty_tracks` | destructive | native, uxp, menu | native, uxp, menu | LIVE 2026-12-03 (27.0.0) |
| `native_undo` | destructive | native, menu, uxp | native, menu, uxp | LIVE 2026-12-03 (27.0.0) |
| `hks_handover` | write | uxp | uxp | LIVE 2026-11-26 (27.0.0) |
| `hks_status` | write | uxp | uxp | LIVE 2026-11-26 (27.0.0) |
| `dialog` | destructive | premiere_ui, menu, uxp | premiere_ui, menu, uxp | LIVE 2026-12-03 (27.0.0.88) |
| `compile_sequence` | write | uxp | uxp | LIVE 2026-11-30 (27.0.0.88) |
<!-- END GENERATED: COMMAND_TABLE -->
