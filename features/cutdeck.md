# cutdeck features

## CutDeck helper
- what: Local websocket service (ws://127.0.0.1:7891) that runs CutDeck jobs (rough cut, transcribe, sync plan) and relays live-Premiere commands between agents and the panel.
- cli: `python -m cutdeck.helper` @ cutdeck/helper.py :: --jobs-dir
- trace: `main` @ cutdeck/helper.py > `serve` @ cutdeck/helper.py > `dispatch` @ cutdeck/helper.py > `_run` @ cutdeck/helper.py
- effect: job folders under `output/premiere/`, `helper.log`
- verify: CutDeck helper
- status: offline-proven at afa8dc7 (verification/rough-cut-retirement-evidence.md); current helper not restarted/live-confirmed. Live proof at 2ad7576 is historical.

## Rough cut
- current-design: docs/rough-cut.md (JSON audio input, source-snapshot validation, bounded stale-handle recovery and verification limits)
- what: Find silence and filler in the active Premiere sequence and cut them out of a copy of the sequence, natively in Premiere.
- click: `#cut` @ uxp/cutdeck/index.html
- click: `#resume` @ uxp/cutdeck/index.html
- click: `#pill-speech` @ uxp/cutdeck/index.html
- click: `#pill-silence` @ uxp/cutdeck/index.html
- cli: `python -m cutdeck.rough_cut <sequence.json> --cuts-json <cuts.json>` @ cutdeck/rough_cut.py :: --dry-run
- trace: `bindPrimaryActions` @ uxp/cutdeck/core/panel.js > `onCut` @ uxp/cutdeck/main.js > `onCut` @ uxp/cutdeck/features/roughCut.js > `doCut` @ uxp/cutdeck/features/roughCut.js > `nativeCut` @ uxp/cutdeck/features/roughCut.js
- needs: helper running; the active sequence open in Premiere
- effect: a new sequence `<name> — CutDeck <id>`; the original is untouched; the project is saved before the copy is made (Premiere can quit mid-cut, PREMIERE_FACTS.md)
- verify: CutDeck panel (UXP)
- status: proven offline 2026-10-11: JSON analysis, source-snapshot refusal, exact native golden and bounded handle recovery; live Premiere confirmation remains pending (verification/rough-cut-retirement-evidence.md)

## Sync sequence
- what: Match every clip by its own audio and lay them on their own tracks in a copy named `<sequence>_Synced`.
- click: `#sync` @ uxp/cutdeck/index.html
- trace: `bindPrimaryActions` @ uxp/cutdeck/core/panel.js > `onSync` @ uxp/cutdeck/main.js > `onSync` @ uxp/cutdeck/features/sync.js > `doSync` @ uxp/cutdeck/features/sync.js > `syncSequence` @ uxp/cutdeck/timeline/nativeSync.js
- effect: `<sequence>_Synced` copy; helper `plan_sync` job
- verify: CutDeck panel (UXP)
- status: traced: read doSync; not run live this session

## Camera cuts in any footage
- what: List the changes of shot of a footage file for any project: hard cuts, dissolves, fades through black and flashes through white; built for MGI's one-section-per-contestant split, lifted out of the HKS cut-point detector.
- cli: `python -m cutdeck.camera_cuts <video> [--cache DIR]` @ cutdeck/camera_cuts.py :: main
- python: `Backend().camera_cuts(media_path)` @ cutdeck/ai_backend.py, then `status` / `result` (paged)
- trace: `camera_cuts` @ cutdeck/ai_backend.py > `_on_camera_cuts` @ cutdeck/helper.py > `detect_file` @ cutdeck/camera_cuts.py
- needs: ffmpeg and ffprobe on PATH; for `Backend`, the helper running (it holds the CPU lane, so a Sync waits)
- effect: `{fps, cuts: [{frame, seconds, kind, start_frame, end_frame}]}`; caches the scan under %TEMP%/hks_cutpoints; changes nothing in Premiere
- note: not changes of shot: punch-ins, pans, lighting changes, overlays, strobes on one shot. Not found: wipes, graphic stings, hard cuts inside a small picture-in-frame window. Hard-cut thresholds tuned on HKS; dissolve/fade/flash thresholds on synthetic clips, eyeballed on one 40-min variety show. About 4 min per 40 min of footage (25 fps)
- verify: Camera cuts (any footage)
- status: proven: tests (real helper socket, real ffmpeg scan), an HKS highlight and a 40-min variety show eyeballed (2026-11-30); not called through the user's running helper yet (it runs the old code until restarted)

## Topic Cut (partly built)
- what: Split a finished host-and-guests recording (live news) into one clip per topic, each starting where the host asks a new question. Today: markers at the topic starts on a duplicate sequence; no razor cuts and no panel button yet.
- cli: `python pp.py add_markers markers="$(cat markers.json)"` @ pp.py :: main
- trace: `main` @ pp.py > `call` @ pp.py > `ask` @ cutdeck/helper_protocol.py
- needs: helper running and the CutDeck panel open on the duplicate sequence; a markers.json of `{start_s, name, comment}` built from the transcript (the topic judgement is done by reading it, not by code)
- effect: Comment markers on the active sequence, one undo step
- note: building blocks with no entry point of their own yet: `classify_frame` @ cutdeck/topic_layout.py (clip or studio layout), `host_turns` @ cutdeck/topic_speakers.py (host or guest voice). Design and findings: projects/hks/design-topic-cut.md; answer key: tests/data/topic_cut_starts_hks290969.json
- verify: Topic Cut
- status: suspected: current behavior not re-proven after source drift; historical proof at commit c279d6b: ran add_markers live on "Footages Copy 01" (31 markers, 1 undo step) and the Topic Cut tests, both with the real episode; the panel button, razor cuts and the topic judge do not exist

## Adjustment layer, matte and freeze frame
- what: Add an adjustment layer, colour matte or frame hold to the timeline (click spans all, Ctrl per clip, Shift every cut; hold: Alt/Shift clones instead of exporting).
- click: `#btn-adj` @ uxp/cutdeck/index.html
- click: `#btn-matte` @ uxp/cutdeck/index.html
- click: `#btn-hold` @ uxp/cutdeck/index.html
- trace: `bindAdjustmentButtons` @ uxp/cutdeck/core/panel.js > `onAdjust` @ uxp/cutdeck/main.js > `createAdjustFeature` @ uxp/cutdeck/features/adjust.js
- verify: CutDeck panel (UXP)
- status: traced: read the three bindings and main.js wiring; not run

## Panel navigation and tools
- what: One CutDeck panel with four tabs (Cut, FX, Transform, Align; the last one used reopens), Settings, reload, and diagnostic probes folded under Probes in the overflow menu.
- click: `#tab-edit` @ uxp/cutdeck/index.html
- click: `#tab-adj` @ uxp/cutdeck/index.html
- click: `#tab-transform` @ uxp/cutdeck/index.html
- click: `#tab-align` @ uxp/cutdeck/index.html
- click: `#tools-toggle` @ uxp/cutdeck/index.html
- click: `#menu-item-probes` @ uxp/cutdeck/index.html
- click: `#menu-item-settings` @ uxp/cutdeck/index.html
- click: `#menu-item-reload` @ uxp/cutdeck/index.html
- click: `#copystatus` @ uxp/cutdeck/index.html
- click: `#timingprobe` @ uxp/cutdeck/index.html
- click: `#motionprobe` @ uxp/cutdeck/index.html
- click: `#effectprobe` @ uxp/cutdeck/index.html
- click: `#transformprobe` @ uxp/cutdeck/index.html
- click: `#keyframeprobe` @ uxp/cutdeck/index.html
- click: `#alcreateprobe` @ uxp/cutdeck/index.html
- click: `#nativecutprobe` @ uxp/cutdeck/index.html
- click: `#captiontimingprobe` @ uxp/cutdeck/index.html (also `python pp.py run_probe probe=captiontiming`; read by tools/srt_roundtrip.py)
- trace: `bindTabs` @ uxp/cutdeck/core/panel.js > `onTab` @ uxp/cutdeck/main.js
- note: `alcreate` and `nativecut` probes edit the project (they say so in their tooltips); the others are read-only
- verify: CutDeck panel (UXP)
- status: tested: tab switching, per-tab views, busy dot, remembered tab and the Probes fold are covered by tests/cutdeck_one_panel.test.cjs (2026-10-26); not yet run in Premiere

## Transform and Align tabs
- what: Transform tab: edit the selected clip's Motion (incl. Crop) and Opacity rows, laid out as Effect Controls' fx blocks with fold and block reset. Align tab: a frame drawing whose edges and center lines align and whose nine dots on the clip set the anchor, plus Frame/Selection/Group and Distribute.
- click: `#align-refresh` @ uxp/cutdeck/index.html
- click: `#align-probe` @ uxp/cutdeck/index.html
- click: `#align-scale-reset` @ uxp/cutdeck/index.html
- click: `#align-rotation-reset` @ uxp/cutdeck/index.html
- click: `#align-copy` @ uxp/cutdeck/index.html
- click: `#align-line-left` (and the other five `#align-line-*`) @ uxp/cutdeck/index.html
- trace: `alignPanel` @ uxp/cutdeck/main.js > `bind` @ uxp/cutdeck/core/alignPanel.js
- needs: clips selected in Premiere; with none selected these only refuse ("Select a clip")
- verify: CutDeck panel (UXP)
- status: suspected: current behavior not re-proven after source drift; historical proof at commit 2ad7576 for the refusal path only (VERIFY.md live run 2026-09-28); success path on a real selection unproven

## Job calls from scripts (Backend)
- what: Start and read CutDeck jobs from Python: `transcribe`, `camera_cuts` and `premiere_rough_cut` (the live sequence, no XML: panel read -> `prepare` -> `start`, then the `apply_cuts` command), `status` and paged `result`. Premiere commands go through `pp.py` or `Backend().premiere`.
- python: `Backend()` @ cutdeck/ai_backend.py
- trace: `premiere_rough_cut` @ cutdeck/ai_backend.py > `premiere` @ cutdeck/ai_backend.py > `_ask` @ cutdeck/ai_backend.py
- needs: helper running; the panel open for `premiere_rough_cut` and Premiere commands
- verify: CutDeck helper
- status: `premiere_rough_cut` proven against a real helper with a stubbed panel read (tests/test_cutdeck_mcp_backend.py, 2026-10-07); not run against live Premiere

## Rough cut in one command (pp)
- what: The panel's Rough Cut for agents, in one call: read the marked range (or set it), analyse the silence in a helper job, cut a copy. Presets are the entries of `cutdeck/rough_cut_presets.yaml` (name, overlay, when to use, evidence), read by the helper, the command and its help. `apply: false` only plans and returns the `job_id` for `apply_cuts`.
- pp: `rough_cut(preset, speech_protection, apply, audio_track?, sequence?, in_ticks?, out_ticks?)`
- skill: `.claude/skills/rough-cut/SKILL.md` (how to run, judge and improve a preset)
- trace: `call` @ pp.py (rough_cut) > `_rough_cut` @ cutdeck/commands/rough_cut.py > `read_audio_range` (panel) > `prepare`/`start`/`status` @ cutdeck/helper.py > `apply_cuts` (panel)
- needs: helper and panel; In/Out marks or `in_ticks`/`out_ticks`; no other helper job running
- effect: a copy in CutDeck > Rough Cuts; applying saves the project first; job files in `output/premiere/<job_id>/`
- verify: Rough cut command and presets
- status: live-proven 2026-12-01 on Premiere 27.0.0.88, plan-only and the full default call on a copied project (PREMIERE_FACTS route proof)

## Timeline transcript (pp)
- what: What a sequence says and where, without transcribing it again: each source file's transcript (made once by `transcribe`) mapped through one audio track's clips onto the timeline in exact ticks, word times tightened to the audio. Lines, phrase search, and every clip edge with audible sound at the cut (`cuts_in_sound`). Speed-changed clips are mapped. Works the same on a rough cut, a copy or a re-cut. Each file's transcript is the one `transcribe` last returned; a file with transcripts in both Thai and English gets a `warnings` line with the call that switches (also returned by cut by words, plan pieces and keep words).
- pp: `timeline_transcript(sequence?, track?, query?, from_ticks?, to_ticks?, offset, limit)`
- cli: `python -m cutdeck.timeline_transcript --prproj <file> --sequence <name>` @ cutdeck/timeline_transcript.py :: main (a saved project, no Premiere)
- trace: `call` @ pp.py (timeline_transcript) > `_timeline_transcript` @ cutdeck/driver_commands.py > `read_timeline` (panel) > `build` @ cutdeck/timeline_transcript.py > `source_words` > `store.latest_transcript_job`
- needs: helper and panel; each source transcribed once (`missing` lists the rest)
- effect: `output/timeline_transcripts/<sequence>-<track>.json` (every line and word), level envelopes in `output/timeline_transcripts/levels/`
- verify: Timeline transcript and cut by words
- status: live-proven 2026-11-22 on Premiere 27.0 (docs/TIMELINE_LISTEN.md)

## Cut by words (pp)
- what: Remove phrases (by their words, or a tick span) from a COPY of a sequence, each cut in the pauses around them, then read the copy back to prove the words are gone and no cut landed in speech.
- pp: `cut_words(result_name, remove, sequence?, track?, keep_ms=250)`
- trace: `_cut_words` @ cutdeck/driver_commands.py > `plan` @ cutdeck/word_cut.py > `cut_copy` (panel) > `build` @ cutdeck/timeline_transcript.py
- effect: a new sequence `result_name`; the source is never edited
- verify: Timeline transcript and cut by words
- status: live-proven 2026-11-22 on a scratch rough cut: 3 fillers removed, 0 new cuts in sound; phrases inside continuous speech are removed but their cuts are reported in sound (no pause to cut in)

## Keep words on a copy (pp)
- what: Keep only these phrases of a sequence, in its order, on a copy made by cut_copy (every track and layer kept); spans placed in the source's pauses; read back.
- pp: `keep_words(result_name, keep, sequence?, track?, pad_ms=60, pad_in_ms=30, wordless_ms=0)`
- trace: `_keep_words` @ cutdeck/driver_commands.py > `keep_ranges` @ cutdeck/word_cut.py > `cut_copy` (panel)
- verify: Timeline transcript and cut by words
- status: live-proven 2026-11-22 on a 7-track scratch: every track kept, 0 cuts in sound

## Paste several pieces at once (pp)
- what: Pieces of a source sequence (yt, a rough cut, a split), in play order, into an existing sequence in place or into a new copy of a 9:16 template (a Short); the default for any copy of several pieces: every track, effect and Graphic kept, a fixed number of edits whatever the piece count, temporaries removed, saved before and after. The template's own clips stay where the Short doesn't cover them. paste_from refuses a third paste into one target without per_piece_reason, so a Short can't fall back to piece by piece silently.
- pp: `paste_pieces(source, target, pieces=[{from_ticks,to_ticks}], template="", at_ticks=0)`
- trace: `_paste_pieces` @ cutdeck/commands/pieces.py > `make_subsequence`, `cut_copy`, `_arrange` (4 build_sequence steps, clone `ranges`), `_paste_from`, `remove_piece`; guard `_paste_from_guarded`
- verify: Derive a Short at fixed cost (VERIFY.md)
- status: live-proven 2026-11-26 on a scratch project: 40 pieces in 47.5 s, 0 missing / 0 unexpected; edges render identical to paste-per-piece

## Plan a Short by its words (pp)
- what: Give the phrases to keep, in order; each piece's In/Out is placed in the source file's own pauses around its words; returns items for premiere_build_sequence. Edits nothing.
- pp: `plan_pieces(keep, sequence?, track?, pad_ms=60, pad_in_ms=30, wordless_ms=0)`
- trace: `_plan_pieces` @ cutdeck/driver_commands.py > `plan_pieces` @ cutdeck/word_cut.py > `build` @ cutdeck/timeline_transcript.py
- verify: Timeline transcript and cut by words
- status: live-proven 2026-11-22: a reordered 3-piece Short built from its items read back with 0 cuts in sound

## General Premiere control (pp)
- what: Hand-level control of Premiere for agents. `premiere_read_timeline`, `premiere_list_project`, `premiere_open_sequence`, `premiere_set_playhead`, `premiere_set_in_out`, `premiere_select_clips`, `premiere_edit_clips` (move, trim, enable/disable, rename, remove, in one undo step), `premiere_place_media` (overwrite, insert, nest), `premiere_list_effects`, `premiere_add_effect`, `premiere_set_param` (any effect parameter or keyframe), `premiere_remove_markers`, `premiere_import_files`, `premiere_save_project` and `premiere_export_frame` (a PNG of a frame; a script reading frames at many ticks uses `cutdeck.program_frame.read_frame`, from memory and 3x faster: .claude/skills/verify-cutdeck/SKILL.md "Frames at many ticks"). Plus `premiere_screenshot`, a PNG of the whole Premiere window (no panel needed). Clips are addressed by id `V<n>@<start_ticks>`. Every route, and what UXP cannot reach (razor, link, targeting, undo): docs/PREMIERE_CONTROL_MAP.md.
- trace: `call` @ pp.py (edit_clips, from cutdeck/driver_commands.py) > `premiere` @ cutdeck/helper.py > `handle` @ uxp/cutdeck/features/driver.js > `editClips` @ uxp/cutdeck/timeline/control.js
- trace: `call` @ pp.py (screenshot) > `premiere` @ cutdeck/helper.py > `capture` @ cutdeck/screenshot.py
- needs: helper running and the CutDeck panel open (reloaded, so it has timeline/control.js); `premiere_screenshot` needs the helper and Premiere not minimised, not the panel
- verify: CutDeck panel (UXP); CutDeck helper
- status: live-proven 2026-11-21 on Premiere 27.0.0: every tool ran through the helper on scratch sequences in a real project (docs/PREMIERE_FACTS.md *General control live pass*). The live pass found and fixed a double-shift on ripple removes and made place_media fail when nothing lands. Not run through an MCP client session itself (the same helper path was used).

## Subclips and multicam (pp)
- what: `premiere_make_subclip` makes a named subclip of an imported file between two source times (soft or hard boundaries, video and/or audio only). `premiere_create_multicam` builds a multicam source sequence from 2 to 16 camera files, synced by audio through Premiere's own Create Multi-Camera Source Sequence dialog, and can also make an edit sequence holding it. `premiere_multicam_cut` switches angles at given times on that edit sequence. All three save the project and read the result back from the save.
- trace: `call` @ pp.py (make_subclip) > `_make_subclip` @ cutdeck/driver_commands.py > `addSubclip` @ uxp/cutdeck/timeline/control.js
- trace: `call` @ pp.py (create_multicam) > `create_multicam` @ cutdeck/multicam.py > `multicam_dialog` @ cutdeck/premiere_ui.py; `finishMulticam` @ uxp/cutdeck/timeline/control.js
- trace: `call` @ pp.py (multicam_cut) > `multicam_cut` @ cutdeck/multicam.py > `invoke` @ cutdeck/menu.py
- needs: helper running and the CutDeck panel open; create_multicam takes the keyboard briefly and needs the dialog's Synchronize Point left on Audio (it refuses otherwise); Premiere not minimised.
- verify: CutDeck panel (UXP); CutDeck helper
- status: live-proven 2026-11-30 on 27.0.0 in a scratch project (docs/PREMIERE_FACTS.md *Subclips*, *Multicam*). create_multicam imports the camera files again, so the project gets one more item per file.

## Premiere menu and keyboard commands (pp)
- what: Run what the panel API cannot do. `premiere_list_menu` and `premiere_menu_command` run any Premiere menu item by its path, e.g. "Edit > Undo", "Sequence > Add Edit to All Tracks", "Clip > Unlink". `premiere_list_key_commands` and `premiere_key_command` press any bound shortcut from the user's .kys, e.g. cmd.edit.rippledelete. Timeline commands first focus the named timeline (Window > Timelines > name) and check the active sequence. Dialog items and quit/close/open/import/export/save-as items are refused.
- trace: `call` @ pp.py (menu_command) > `premiere` @ cutdeck/helper.py > `run_focused` @ cutdeck/keys.py > `invoke` @ cutdeck/menu.py
- trace: `call` @ pp.py (key_command) > `premiere` @ cutdeck/helper.py > `run_command` @ cutdeck/keys.py > `press_command` @ cutdeck/keys.py
- needs: Premiere running on Windows, not minimised, and the helper running (it runs these). Timeline focus also needs the CutDeck panel (to open and check the sequence). Also `python pp.py menu_command path="Edit > Undo"`.
- verify: CutDeck helper
- status: live-proven 2026-11-21 on 27.0.0 through the MCP tools: razor via menu and via keys, Undo/Redo via menu, Link/Unlink, ripple delete via Shift+Delete, End via the Program Monitor, File > Exit refused. Ctrl+Z and a Ctrl+Alt binding did nothing as keys (use the menu). Re-run 2026-11-21 after moving into the helper: menu_command (Window > Timelines, Edit > Undo) and key_command (End via the Program Monitor) worked from the helper process.

## Premiere native commands (pp)
- what: Reach Premiere through the CutDeck Bridge Control Surface plugin (`tools/native-cutdeck/`): no input and no foreground. With focus timeline `native_command` opens the sequence, which focuses its timeline in the background; focus program or effect_controls goes through the Bridge once that panel's focus id has a live proof (`native_registry.FOCUS_SPECS`), and until then, like source and project, presses the panel's shortcut, which takes the foreground (issue 324 B4). `premiere_native_list_commands` pages Premiere's whole command table and `premiere_native_command` runs one command by its id (e.g. global cmd.edit.undo); `premiere_native_mixer` reads and sets the track mixer; `premiere_native_lumetri` reads, changes and resets Lumetri on the clip the Lumetri panel is bound to; `premiere_native_transport` reads the transport and plays, stops, goes to start or jogs.
- trace: `call` @ pp.py (native_command) > `premiere` @ cutdeck/helper.py > `run_focused` @ cutdeck/keys.py > `call` @ cutdeck/native_bridge.py
- trace: `call` @ pp.py (native_mixer) > `premiere` @ cutdeck/helper.py > `_call` @ cutdeck/commands/native.py > `call` @ cutdeck/native_bridge.py
- needs: Premiere 27.0 on Windows with CutDeck Bridge installed and added under Preferences > Control Surface, and the helper running. `native_command` with focus timeline also needs the CutDeck panel.
- verify: CutDeck helper
- status: live-proven 2026-12-03 on Premiere 27.0.0 through pp.py on a fixture copy (PREMIERE_FACTS route proof): Add Edit and Undo with focus null, mixer mute, Lumetri on a selected clip, transport. `native_command` with focus timeline was not run through this command. Offline: tests/test_cutdeck_native_commands.py (fake bridge).

## Live Premiere CLI
- what: Send one live command (status, read_sequence, apply_cuts, add_markers, run_probe, inspect_selection) to the panel through the helper.
- cli: `python pp.py <command>` @ pp.py :: main
- cli: `python -m cutdeck.live_check` @ cutdeck/live_check.py :: main
- trace: `main` @ pp.py > `call` @ pp.py > `ask` @ cutdeck/helper_protocol.py
- verify: CutDeck helper
- status: suspected: current behavior not re-proven after source drift; historical proof at commit 2ad7576 for `--help` (lists the ten commands); live commands need Premiere + panel and were not run this session

## Read a Premiere project
- what: Print a read-only JSON summary of a `.prproj` (tracks, mute state, clip disable), check anchors, and read pixels.
- cli: `python -m cutdeck.prproj_reader <project>` @ cutdeck/prproj_reader.py :: --sequence
- cli: `python -m cutdeck.prproj_anchor_check` @ cutdeck/prproj_anchor_check.py :: main
- cli: `python -m cutdeck.prproj_pixels` @ cutdeck/prproj_pixels.py :: main
- trace: `main` @ cutdeck/prproj_reader.py
- verify: Premiere project readers
- status: proven @ 2ad7576 for `prproj_reader --help`; not run on a project

## Check a Short against the written rules
- what: Flag each 9:16 timeline in a saved `.prproj` that breaks the measurable 1RaceClub Shorts rules: moving race video over 3 s, a box outside the safe zone, a title not ending on a cut. Exit 1 when anything is flagged.
- cli: `python -m cutdeck.shorts_check <project>` @ cutdeck/shorts_check.py :: --sequence, --feed
- trace: `main` @ cutdeck/shorts_check.py > `check_sequence` @ cutdeck/shorts_check.py > `read_project` @ cutdeck/prproj_reader.py
- verify: Shorts rule check (issue 128)
- status: proven 2026-11-23 offline on the saved 11-21 and 11-22 projects; no fresh trial on unseen Shorts yet

## Premiere's crash data kept after a panel loss
- what: When the CutDeck panel disconnects with a command in flight (Premiere crashed or the panel was reloaded mid-command), the helper keeps Premiere's own crash data before Premiere deletes it: its Sentry folder (polled 30 s for the dump), the tail of the two newest UXP logs and `lost.json` naming the commands in flight. Nothing to run: look in `output/premiere/crashes/<time>/` after a crash.
- trace: `Jobs.disconnect` @ cutdeck/helper.py > `capture` @ cutdeck/crash_capture.py
- verify: crash capture
- status: proven 2026-12-01 live with a killed Premiere (no dump from a kill); a real crash's dump not caught yet

## The user's own edits between saves
- what: Diff consecutive saves of one `.prproj` (auto-saves or manual), use successful helper commands to flag possible attribution on explicitly named sequences, and show the remaining changes as candidate manual edits; with `--corrections`, score the issue 129 trial (pass at half the spoken corrections found).
- cli: `python -m cutdeck.save_diff <save>... --log output/premiere/premiere_commands.jsonl` @ cutdeck/save_diff.py :: --corrections, --json
- trace: `main` @ cutdeck/save_diff.py > `report` @ cutdeck/save_diff.py > `diff` @ cutdeck/save_diff.py > `read_project` @ cutdeck/prproj_reader.py
- verify: save diff minus the command log, #129
- status: proven 2026-11-23 offline on the 11-22 LV GP auto-saves and the live helper's log; the trial session itself has not run

## HKS episode drafts (โหนกระแส)
- what: Analyse an HKS episode offline (breaks, clock, layout, turns, sponsors, topics), have a select-only judge pick the cut, then draft the long form, FB and 1-min versions as source ranges and as a `build_sequence` request for a copy. The plan and every step's numbers: projects/hks/build-plan.md.
- cli: `python -m cutdeck.hks_judge prompt|apply <day folder> --task <task>` @ cutdeck/hks_judge.py :: sponsors, topics, cut, hook, fb, minute
- cli: `python -m cutdeck.hks_draft --all G:\Me\Works --check` @ cutdeck/hks_draft.py :: --holdout
- cli: `python -m cutdeck.hks_versions --all G:\Me\Works --prompt|--check` @ cutdeck/hks_versions.py :: --holdout
- cli: `python -m cutdeck.hks_assemble <day folder> --check --out <request.json>` @ cutdeck/hks_assemble.py
- cli: `python -m cutdeck.hks_prime <day folder | footage file> ...` @ cutdeck/hks_prime.py :: fills the scan, layout and clock caches from one decode (run first on a new day; optional)
- cli: analysis and finishing checks: hks_episode, hks_breaks, hks_layout, hks_turns, hks_rough, hks_tighten, hks_covers, hks_finish, hks_bleep, hks_reels (each `--all G:\Me\Works --check`)
- trace: `request` @ cutdeck/hks_assemble.py > `draft` @ cutdeck/hks_draft.py > `kept_runs` @ cutdeck/hks_judge.py
- verify: HKS episode pipeline (projects/hks/build-plan.md)
- status: offline only (2026-11-23), on 8 tuning days with the holdout run once where a step allows it; no live build of a draft yet (it needs a copied project the user opens)

## HKS handover gates (pp + panel)
- what: The helper saves, reads the save, runs every HKS gate on a draft by its GUID, checks a written answer for every active do-confirm rule in projects/hks/registry/, copies the save into CutDeck/Drafts and stores a signed record keyed by GUID and cut hash. The panel's HKS Gates section shows every sequence as pass, fail (gate id and value) or ungated from those records only.
- pp: `hks_handover(sequence, body_from=0, show_end?, answers?, overrides?, by="agent")`, `hks_status(mark_baseline=false)`
- cli: `python -m cutdeck.hks_handover --prproj <file> --sequence <guid|name> --from <s> [--answers <json>]` @ cutdeck/hks_handover.py (a saved project, no Premiere)
- trace: `_hks_handover` @ cutdeck/commands/hks.py > `save_project` (panel) > `handover` @ cutdeck/hks_enforce.py > `run` @ cutdeck/hks_gates.py > `append` @ cutdeck/hks_gate_store.py; panel `features/hks.js` > `hks_status` > `status` @ cutdeck/hks_enforce.py
- verify: HKS handover gates (VERIFY.md)
- status: live-proven 2026-11-26 on a copy of the 1125 save (run 20261126-163421-hks-gates): 1125 v1 red in the panel; menu label and duplicate show as ungated

