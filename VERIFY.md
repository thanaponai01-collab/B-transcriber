include: .drive/preset-selection/VERIFY.md
# VERIFY

include: verification/rough-cut.md

Each feature lists the commands that prove it. A check passes when its command exits 0.
Run them all with `python <verify-loop>/scripts/verify.py run`. Baseline (2026-09-28): 1036 pytest passed / 8 skipped, 558 node passed.

## Cue segmentation and subtitles
- test: `python -m pytest tests/test_cue_conform.py tests/test_cues_grouping.py tests/test_cues_policy_config.py tests/test_cues_short_tail.py tests/test_cues_space_break.py tests/test_cues_split_dp.py tests/test_subtitle_layout.py tests/test_subtitles.py tests/test_srt_roundtrip.py -q -p no:cacheprovider`
- fail-signal: AssertionError
- fail-proof: broke the silence-gap comparison in cues/split.py (gap_ms x1000), test_cues_* went red, reverted
- fail-proof (2026-10-22, frame-exact SRT): in subtitles.frame_cues, wrote the nearest ms instead of the floor, dropped the one-frame minimum, dropped the sub-frame gap close, and dropped the overlap guard; test_subtitles went red on each, reverted

## Audio ingest
- test: `python -m pytest tests/test_audio_decode.py tests/test_audio_windows.py tests/test_denoise_inmemory.py tests/test_phase3_ingest.py tests/test_stitch_fuzzy_seam_text.py tests/test_stitch_seam_window.py tests/test_stitch_subword_coincidence.py tests/test_audio_windows_speech_spans.py -q -p no:cacheprovider`
- fail-signal: AssertionError
- fail-proof: disabled the zero-gap span merge in audio/windows.py, test_audio_windows/test_phase3_ingest went red, reverted

## Engines
- test: `python -m pytest tests/test_engine_base_unload.py tests/test_engine_config_validation.py tests/test_engine_contract_import_direction.py tests/test_engine_unload_order.py tests/test_faster_whisper.py tests/test_faster_whisper_path_scoping.py tests/test_faster_whisper_truncation_recovery.py tests/test_faster_whisper_short_span_recovery.py tests/test_self_ensemble.py -q -p no:cacheprovider`
- fail-signal: AssertionError
- fail-proof: no-op'd _release() in engines/base.py unload(), test_engine_base_unload went red; also removed gc.collect() and the empty_cache() call, and forced the CUDA check on, test_engine_unload_order went red on each (gc.collect() and empty_cache() removal had stayed green before), reverted
- fail-proof: set `_MAX_LENGTH` back to 448 in engines/faster_whisper.py (the old 224-token window limit), test_a_looping_window_is_decoded_again_at_the_library_limit_and_replaces_its_first_decode went red, reverted

## Reconcile and pipeline
- test: `python -m pytest tests/test_console_safe_print.py tests/test_export_job_layout.py tests/test_improvements_202607.py tests/test_job_resumability.py tests/test_engine_safety_resume_identity.py tests/test_phase1_robustness.py tests/test_phase2_config.py tests/test_phase3_llm_reconcile.py tests/test_pipeline_plan.py tests/test_pipeline_refine.py tests/test_pipeline_run_config_fallbacks.py tests/test_smoke.py tests/test_thai_atoms.py tests/test_coverage_guard.py tests/test_review.py tests/test_service.py tests/test_system_spec_sync.py -q -p no:cacheprovider`
- fail-signal: AssertionError
- fail-proof: narrowed the candidate set in reconcile.py to engine A only, test_smoke went red, reverted

## Word-start alignment (word_align)
- test: `python -m pytest tests/test_word_align.py -q -p no:cacheprovider`
- fail-signal: AssertionError
- fail-proof: dropped the never-go-backwards clamp in word_align.retime_starts, test_starts_never_go_backwards_and_a_word_keeps_one_ms went red, reverted
- fail-proof: dropped the music-bed gate in word_align.snap_to_sound, test_no_snap_where_the_sound_never_drops_into_a_real_pause went red, reverted
- fail-proof: let snap_to_sound walk back past the previous word's start, test_the_second_word_of_a_phrase_keeps_its_start went red, reverted (unbounded, it added 134 one-ms words over the 14 clips)
- speed (2026-11-24, hks_studio clip, 2-3 runs each): alignment adds 3.2-3.5 s to a 3-minute clip (run_file_job 18.0-18.3 s vs 14.8 s without), down from 17.7 s (32.2 s vs 14.5 s); the model is the torchaudio checkpoint models/wav2vec2-th-ctc.pt (export: requirements.txt), loading in 1.4 s instead of 15.7 s, with no transformers import; its words are identical to the Hugging Face model's on all 14 clips
- long file: the 103-minute tiw source runs end to end in 293 s, 0 overlapping cues, no word starting before the previous one
- ends (2026-11-24): fail-proofs, each went red then reverted: no hysteresis in word_align.snap_end_to_sound → test_flickering_room_noise_still_makes_a_pause; a 400 ms limit on the walk back → test_an_anchor_deep_in_the_pause_walks_back_to_the_word_s_end; no tail mode → test_an_anchor_in_room_noise_walks_back_to_the_word_not_on_through_the_noise; the CTC anchor not kept before the next word, or an end past the next word kept → test_a_last_letter_inside_the_next_word_is_kept_before_it_and_an_end_past_it_is_dropped; its pause check → test_no_end_snap_without_a_real_pause; a touching cue's end moving → test_a_cue_followed_by_a_gap_ends_with_its_last_word_and_a_touching_cue_does_not_move; a cue end moving below its start → test_a_gapped_cue_whose_end_moves_far_back_does_not_reach_into_the_previous_cue
- ends live (replay, heldout): word ends before a pause within one 25 fps frame 11% (Whisper) → 72%, |err| median 140 → 20 ms, p90 180 ms (452 offsets); cue ends followed by a gap 24% → 70%. The ruler's offset is where 100 ms of quiet begins, one per pause; quiet is the room's noise + 6 dB or 30 dB under the speech's peak (taken before the fall, not sliding down the tail), whichever is higher; touching cues are not scored. Same caveat as starts: the ruler and the snap read the same waveform, and settings were chosen looking at both sets. Of the ruler's speech ends (tune + heldout, vlog left out), words with no end found went 209 → 67. By eye: tail mode moves ends 1-9 ms along the fall and clipped no soft syllable in 16 samples; the remaining misses with an end found are mostly speech Whisper never transcribed. Hand-cut gold shorts, 5 cue ends before a gap: |err| median 120 → 30 ms. Gold gate unchanged (CER_thai 0.0530, cue_BER 0.3214, 0 overlaps)

## Thai cue legality lint
- test: `python -m pytest tests/test_thai_lint.py -q -p no:cacheprovider`
- fail-signal: AssertionError
- fail-proof: swapped first/last edge token in thai/lint.py, test_thai_lint went red, reverted

## Eval harness and gate
- test: `python -m pytest tests/test_eval_aggregation.py tests/test_eval_baseline_partitioning.py tests/test_eval_gate.py tests/test_eval_paired.py tests/test_eval_run_schema_migration.py tests/test_metrics_v2.py tests/test_metrics_v3.py tests/test_metrics_v4.py tests/test_phase6_evalperf.py tests/test_phase7_makegold.py tests/test_phase_a_ci.py -q -p no:cacheprovider`
- fail-signal: AssertionError
- fail-proof: made the gate skip the regression test in eval/gate.py, test_eval_gate went red, reverted

## Rough cut command and presets
- path: cutdeck/commands/rough_cut.py, cutdeck/rough_cut_presets.yaml, .claude/skills/rough-cut/SKILL.md
- test: `python -m pytest tests/test_cutdeck_rough_cut_command.py tests/test_cutdeck_sound_guard.py tests/test_cutdeck_rough_cut_retirement.py -q`
- fail-signal: any failure; every preset in the list is run by the first two files
- fail-proof (2026-12-01): with the helper's old hardcoded check (`preset not in {"aggressive", "standard"}`) put back, `test_a_preset_added_to_the_file_works_with_no_code_change` goes red; reverted.
- live (2026-12-01, run `20261201-124708-rough-cut-command`, 27.0.0.88): `apply: false` on a copy of the scratch (0-45 s of speech): 10 cuts / 26.4 s (aggressive), 8 / 25.1 s (standard), 9 s; In/Out read back as set; a 150% clip and preset `fast` refused by name.
- live, full default call (2026-12-01, run `20261201-130533-rough-cut-apply`, a copied project): 45 s of speech → copy 18.6 s (10 cuts, 26.4 s), source untouched, `cuts_in_sound` 0 sound / 1 tail, transcripts mapped (no ASR pass), 7 s; no In/Out marks refused by name.
- blind spot: a long-form cut and a first-time source transcription through this command are not run live (the worktree has no model).

## Rough cut pause ruler
- path: scripts/timeline_listen/pause_ruler.py, scripts/timeline_listen/pause_set.json, scripts/timeline_listen/PAUSE_RULER.md
- test: `python -m pytest tests/test_pause_ruler.py -q`
- fail-signal: any failure
- fail-proof (2026-12-01): no join counted as a removed pause (`and not holds_word(o0, i1)` -> `and False`): 5 of 6 tests red; reverted.
- real data (2026-12-01, needs the projects on E: and the stores named in PAUSE_RULER.md; reran from an empty plan cache with the stored-transcript check, same numbers): `pause_ruler.py self --plant 5` PASS on 24 of 24 sources; `run --family 1raceclub` then `compare aggressive standard --family 1raceclub --split heldout`: +6.9 [+1.6, +11.8] edits per minute.
- blind spot: HKS finals are not scorable yet (raw parked on A1); no long-form YouTube taste in the set.

## CutDeck helper
- test: `python -m pytest tests/test_cutdeck_driver_commands.py tests/test_cutdeck_frame_bounds.py tests/test_cutdeck_helper_restart.py tests/test_cutdeck_helper_v2.py tests/test_cutdeck_live_check.py tests/test_cutdeck_live_premiere.py tests/test_cutdeck_mcp_backend.py tests/test_cutdeck_native_plan_golden.py tests/test_cutdeck_panel_wire.py tests/test_cutdeck_phase0.py tests/test_cutdeck_phase1.py tests/test_cutdeck_phase2.py tests/test_cutdeck_phase4.py tests/test_cutdeck_phase5.py tests/test_cutdeck_phase6.py tests/test_cutdeck_plan_sync_bridge.py tests/test_cutdeck_premiere.py tests/test_cutdeck_preview.py tests/test_cutdeck_sequence_json.py tests/test_cutdeck_sequence_mixdown.py tests/test_cutdeck_stacked_track_e2e.py tests/test_cutdeck_sync_audio.py tests/test_cutdeck_sync_plan.py tests/test_cutdeck_words.py tests/test_cutdeck_audio_extract.py tests/test_cutdeck_helper.py tests/test_cutdeck_rough_cut_cli.py tests/test_cutdeck_rough_cut_retirement.py tests/test_cutdeck_native_commands.py -q -p no:cacheprovider`
- fail-signal: AssertionError
- fail-proof: the driver-command tests (test_cutdeck_live_premiere.py, offline mode) went red when read_sequence returned nothing; cutdeck/live_check.py's tests went red when it stopped at the wrong step, dropped the missing-command stop, lost the panel hint, or always exited 0, or counted the panel's all-clips fallback as a selection (that last one was a real bug found in the live run); reverted

- test (2026-12-01, pp.py and the helper's argument check and panel queue): `python -m pytest tests/test_cutdeck_helper_v2.py -q -p no:cacheprovider -k "pp or key_the_command or take_turns or whole_timeout"` (pp types key=value by the helper's table and keeps a text param text; `-q` projects; an answer over MAX_PRINT goes to a file with its shape; `help <command>` describes a command without a helper; the helper refuses a key the command does not take, build_sequence's options excepted; several callers take turns at the panel; a call that waited its turn still gets its whole timeout)
- fail-proof: `take_turns` red without the `panel_turn` lock (08051ba7^), `whole_timeout` red with the shared deadline (08051ba7)
- live (2026-12-01, worktree helper on :7891, main panel, `output/verify-cutdeck/runs/20261201-*-pp-live/` in the main checkout): 11/11 pp checks (typed write, refused key, typo, build_sequence options, menu route, composite); 8 concurrent reads 1/8 ok on master's helper, 8/8 with the queue; a `set_playhead` sent behind six `read_timeline effects=params`: refused "busy" 3/3 on master's helper, landed exactly 3/3 after ~2.7 s in line with the queue (`panel-queue-live.md`).
- score: `python tools/reach_score.py --designs baseline,pp,mcp --baseline-root <git archive master export>` (docs/command-reach-ledger.md)

- test (2026-11-21, menu and keyboard routes): `python -m pytest tests/test_cutdeck_keys.py -q -p no:cacheprovider`
- fail-proof: each went red on its own and was restored: dropped the Ctrl+Alt-last sort in keys.pick (Ctrl+Alt+Z picked); removed the active-sequence check in run_focused (pressed after a switch); took "close" out of menu.BLOCKED (File > Close Project runnable).

- test (2026-11-23, Premiere command log, #129): `python -m pytest tests/test_cutdeck_command_log.py -q -p no:cacheprovider` (every command through `Jobs.premiere` appends a start and an end record to `<jobs dir>/premiere_commands.jsonl`: args, hint, time with offset, the result of a write or the size of a read, the error of a failure; a helper command's own panel calls are logged too; `_call_driver` has no caller but `Jobs.premiere`; each start names its `caller`, the program and Claude Code session from `helper_protocol.caller`, nested panel calls included)
- test (2026-11-24, command log report): `python -m pytest tests/test_helper_log.py -q` and `python tools/helper_log.py` (per-command calls, time and failures; repeated failures grouped into incidents; calls by caller)
- test (2026-12-01, crash capture): `python -m pytest tests/test_cutdeck_helper_v2.py -q -k "crash or capture or failed_capture or nothing_in_flight"` (a panel lost mid-command copies Premiere's Sentry folder, a dump that appears afterwards, the UXP log tail and `lost.json` into `<jobs dir>/crashes/<time>/`; a failing capture leaves the caller's error alone; a panel closed with nothing in flight captures nothing). Live: kill Premiere during a read and list `output/premiere/crashes/`
- fail-proof: the 4 log tests red on 26ca379 (no log file); skipping the start record turned the same 4 red; a second `_call_driver` caller turned the door test red with "route the call through Jobs.premiere so it is logged"; restored.

- test (2026-11-23, save diff minus the command log, #129): `python -m pytest tests/test_save_diff.py -q -p no:cacheprovider` (`cutdeck/save_diff.py`: clips matched by their full reader record, a same-name remove+add on one track paired as one `changed`; tracks and sequences added/removed, plus sequence markers and frame-size changes; only successful non-read calls fully within a save interval can explain changes on explicitly named sequences; `--corrections` passes at half the spoken corrections found)
- real data (2026-11-23): `python -m cutdeck.save_diff "<project folder>/Adobe Premiere Pro Auto-Save/<project>--*.prproj" --log output/premiere/premiere_commands.jsonl` on the 11-22 LV GP auto-saves 21:29–22:37: the max interview subtitle pass shows as trims (end/source_out, source_in/start), splits, disables and 17 added Graphics, ~1 s per save pair; the live helper's own log (a probe read at 15:41) parses and explains nothing
- fail-proof: made a command that names no sequence explain nothing; the whole-interval test went red; restored.
- blind spot: no stable clip ID survives a save (7,014 of 7,068 track items carry none; ObjectIDs renumber), so a moved clip with a same-name neighbour can pair with the wrong one; the 11-22 user edits at 21:09–21:17 predate the oldest kept auto-save

- test (2026-11-23, cdv call startup): `python -m pytest tests/test_cutdeck_cdv_startup.py -q -p no:cacheprovider` (a cdv round trip leaves asyncio, websockets, ai_backend, the helper, driver_commands, premiere_ui, numpy and PIL unloaded; the standard-library client in cutdeck/helper_protocol.py gives the same replies and errors as Backend against a real serve(), answers pings during a slow reply, and round-trips every frame length and a fragmented reply)
- fail-proof: the first 3 tests red on 26ca379 (before PORT/VERSION moved to cutdeck/helper_protocol.py), green after; removing the pong, the continuation join, or the refusal check in `ask` each turned tests red, restored.
- live (2026-11-23, bench `output/perf/2026-11-23-cutdeck-profile/cdv_bench.py`, helper on :7891 not restarted): fresh-process `cdv.py call read_sequence` timed from outside, 4 alternating block pairs of 6 per side, one warm-up dropped per side; old 26ca379 median 507 ms (477-618, n=24), new median 302 ms (278-359, n=24), 0 failures; the recorded result and the unknown-command error are identical on both sides. `import cdv` 354 ms to 155 ms.

- test (2026-11-28, command file size): `python -m pytest tests/test_command_file_size.py -q -p no:cacheprovider` (cutdeck/driver_commands.py at most 1690 lines, each cutdeck/commands/*.py at most 500)
- fail-proof: red on 6c540d0's 2146-line driver_commands.py, green after the pieces family moved to cutdeck/commands/pieces.py.
- fail-proof (hks): the 1690 limit is red on 609ca78's 1707-line driver_commands.py, green after the hks family moved to cutdeck/commands/hks.py (1649).
- live (2026-11-23, same bench, standard-library client and lazy subprocess/ctypes): c4b47d3 median 281 ms (275-325, n=24), new median 102 ms (97-109, n=24), 0 failures; recorded result, unknown-command record, stdout and exit code identical to c4b47d3; 0 bytes added to the helper log; `doctor` and plain `launch` run live on the new client (`scratch`, `cleanup`, `launch --restart-helper` not run live). Left: python start ~32 ms, argparse + re ~19, socket + client ~9, pathlib/json ~11, first Winsock connect ~4, the command ~4.

## Premiere project readers
- test: `python -m pytest tests/test_prproj_anchor_check.py tests/test_prproj_pixels.py tests/test_prproj_reader.py -q -p no:cacheprovider`
- fail-signal: AssertionError
- fail-proof: read u32 big-endian in cutdeck/prproj_reader.py, test_prproj_reader went red, reverted

## Donor project + import_sequences (issue 130)
- test: `python -m pytest tests/test_prproj_donor.py tests/test_cutdeck_driver_commands.py -q -p no:cacheprovider` and `node --test tests/cutdeck_control.test.cjs`
- fail-signal: AssertionError
- fail-proof: left the Motion value unpatched in cutdeck/prproj_donor.py, test_donor_changes_one_scale... went red, reverted; dropped the appended effect objects in `_graft`, both test_donor_grafts_an_effect... cases went red, reverted
- live (2026-11-23, scratch project `output/issue130/scratch_130.prproj`, runs `20261123-221826-issue130-import-sequences` and `20261123-222215-issue130-full-readback`): `cdv.py call import_sequences` of a plain and a Scale-137.25 donor of `a5_start.prproj` `Gate4`; both imported, all 6 clips' Motion read back equal to the donor, V1 Scale 137.25 only on the patched arm
- compile_sequence (offline `.prproj` compiler, `cutdeck/prproj_compile.py`; HKS draft via `cutdeck/hks_assemble.py`): `python -m pytest tests/test_prproj_compile.py tests/test_hks_assemble.py -q -p no:cacheprovider`
- fail-proof (2026-11-30): skipped the Volume Level patch in `clone_track_item` (and the `level` check), the two level tests and the assemble-shape test went red, restored
- live (2026-11-30, run `20261130-145812-compile-sequence`): 4 video / 2 audio clips, 2 links, Motion and a `like`-cloned Graphic read back. Audio `level` (2026-11-30, run `20261130-162253-compile-sequence-level`, throwaway project): Levels 0.00398 / 0.0447 read back live, one Edit > Undo removed the import.
- live graft + cross-sequence (2026-11-23, run `20261123-223331-issue130-cross-seq-paste`): a donor of `Plattern_FB SIZE` and a donor with its masked Gaussian Blur and Lumetri grafted (`--effect`) onto two testsrc clips, imported, Edit > Copy / Edit > Paste onto another sequence; blur changed only the mask's 208x170 box, Lumetri's 130 params equal the template's

## Shorts rule check (issue 128)
- test: `python -m pytest tests/test_shorts_check.py -q -p no:cacheprovider`
- fail-signal: AssertionError
- fail-proof (2026-11-23): safe-zone bottom back to 1440 (1 red); moving-video limit raised to 99 s (4 red); each restored.
- offline (2026-11-23, `python -m cutdeck.shorts_check` on the saved 11-21 and 11-22 projects): moving race video 3.53 s on `TT russell wall v3`, 5.10 s on v4, under 3 s on v5, equal to the hand measurements in projects/1raceclub/workflow-log.md; 0 flags on the user's `TT editing` (11-21) and `max interview`. Not a fresh trial: every timeline was seen in the first trial and the definitions were set against them. On the 11-21 project the race feed is date-named, so `--feed 10-55-45` is needed (it then measures 1.73 s and 2.3 s).
- fresh trial (2026-11-23, protocol posted on issue 128 before the run): the user's own `tt` timelines in 18 episodes from 2026-09-03 to 11-19 (the other 17 held out, not run). 56 gap-separated runs, 51 flags against a pass line of 1: **not met**. 10 runs are 5-min-plus working stretches, not Shorts. The check measured anything (feed, box or title) on only 22 runs; `FEED` matched no clip on 50 (feeds named `Qualifyin.ts`, `race.mp4`, `fp2.mp4`…), so a missed feed name passes silently. Each flag looked at: safe zone 44, all picture-in-picture boxes of moving feed in older Shorts; the box geometry matches the user's own export (`20260925 - q ant.mp4`, 5 s), so this is the user's practice before the 11-22 safe-zone rule, not a check bug. Moving video 5: the 68-min working stretch; 24.7 s (`TT max radio`) and 3.83 s (`NOR CHAMPENGE BROKE`) in exported Shorts, older practice before the 11-21 rule; two unexported runs. Title 2: both word-by-word subtitles that start on the first frame, so "text on the first frame" also catches subtitles (definition gap). Catching an agent's Short not tested here.

## place_text (text into Premiere via a baked .mogrt)
- test: `python -m pytest tests/test_cutdeck_mogrt_text.py tests/test_cutdeck_text_document.py tests/test_cutdeck_driver_commands.py -q`
- fail-signal: failed
- live: `cdv.py call place_text` on the scratch (2026-11-21, runs `20261121-230511-mogrttext`, `20261121-232401-place-text-busy`): Thai rendered from Basic Title and an AE template, AE text read back, occupied track refused, Undo removes it.
- live Premiere-made multi-layer template and `styles` (2026-11-27, runs `20261127-103637-prgraphic-text`, `20261127-110807-text-full-control`, `20261127-114856-text-styles-all`): text and all 34 style fields baked into the user's CFD template, frames rendered, values read back from the saved project; Graphics and Titles menu sweep read back and undone.

## Premiere UI route (set_speed, edit_text, paste_attributes)
- test: `python -m pytest tests/test_cutdeck_premiere_ui.py -q`
- fail-signal: failed
- fail-proof (2026-11-21): TICKED_MEAN raised to 200 in cutdeck/premiere_ui.py, test_ticked_box_is_told_from_an_empty_one went red, restored
- live: `cdv.py call set_speed | edit_text` on the scratch (run `20261121-233204-close-gaps`): speed 200 / 50+reverse read back, Thai text rendered, each undone with one Edit > Undo.
- live edit_text waits (2026-11-23, runs `20261123-001015-edit-text-sleeps` and `20261123-001809-edit-text-real-footage`, bench `output/perf/2026-11-23-cutdeck-profile/edit_bench.py`): fixed pauses replaced by window waits; median 7.66 s to 4.27 s over bars, 7.73 s to 4.34 s over real footage with Thai text, 0 failures, 0 px changed elsewhere, `left_editing` true 10/10 over real footage (the old check said false 9/9 there).
- live export_frame wait (2026-11-23, bench `output/perf/2026-11-23-cutdeck-profile/ef_bench.py`, alternated old/new blocks with panel reloads): returns once the PNG ends with IEND; last write to return median 110 ms to 30.5 ms on new frames (n=12 each), 111.5 to 31 ms on a repeated frame, 48/48 frames complete and decoded. edit_text regression over bars 4/4, 0 px elsewhere, median 4.07 s.
- live paste_attributes (2026-11-22, `cutdeck.premiere_ui.paste_attributes` on Paste attr test sequences): 58/58 then 744/744 plain V4 pieces read back equal to the source; one Undo reverted the 58; the 10 pre-styled pieces were listed in `differ` (Posterize twice). Through MCP (stdio client → `python -m cutdeck.mcp_server` → helper restarted on this code): `premiere_paste_attributes` listed (53 tools), 58/58 matching, `differ` empty, 2.7 s.

## Subclips and multicam (make_subclip, create_multicam, multicam_cut)
- test: `python -m pytest tests/test_cutdeck_multicam.py tests/test_prproj_reader.py tests/test_cutdeck_premiere_ui.py -q -k "multicam or subclip"`; `node --test tests/cutdeck_control.test.cjs` (add_subclip, finish_multicam)
- fail-signal: failed
- fail-proof (2026-11-30): radio_chosen's threshold raised from 60 to 200 in cutdeck/premiere_ui.py, test_multicam_dialog_reads_audio_sync_and_the_processed_bin_box went red, restored
- live (2026-11-30, scratch project): `cdv.py call make_subclip` (run `20261130-094540-subclip`): hard audio-only 3-4 s subclip read back from the save, a used name refused, one Edit > Undo removed it. `cdv.py call create_multicam` then `multicam_cut` (run `20261130-100731-multicam`): two test cameras synced by audio at their built 2 s offset; cuts 0/3/7 s to cameras 2/1/2 read back from the save and seen in exported frames; five Undo steps restored the uncut clip; camera 9 refused.

## SRT subtitles (srt_subtitles)
- test: `python -m pytest tests/test_cutdeck_srt_subtitles.py -q`; `node --test tests/cutdeck_build_sequence.test.cjs` (clone with a negative v_offset)
- fail-signal: failed
- fail-proof (2026-11-22): SELECTED_ROW set to 29 in cutdeck/srt_subtitles.py, 2 tests went red, restored
- live: `cdv.py call srt_subtitles` on the scratch (run `20261122-222610-srt-captions`, 57): 4 cues to V2 in the "1RC Subtitle" Style, position [0.5, -0.0423], scale 112.5; every Graphic frame-exact; the rendered text matched the user's subtitle within 1 px; `edit_text` edited one.

## Decode language (th / en / auto)
- test: `python -m pytest tests/test_language_choice.py -q -p no:cacheprovider`
- fail-signal: failed
- live (2026-11-22): an English F1 broadcast transcribed with `en` and `auto` (identical, English) vs the default (invented Thai); a Thai source with `auto` identical to `th`; through the helper, `auto` and `en` return their own cached jobs; `auto` held out on 10 unseen files, 10 right (docs/ENGINES.md).

## Several pieces at fixed cost: paste_pieces, the paste_from guard, the razor re-read
- test: `python -m pytest tests/test_cutdeck_driver_commands.py -k "derive or paste or arrange" -q -p no:cacheprovider`, `node --test tests/cutdeck_build_sequence.test.cjs tests/cutdeck_native_cut.test.cjs`
- fail-proof (2026-11-26): the two `razor:` tests fail on master with the live message "razor filler on audio track 0 is not one frame long"; the `ranges` clone test fails on the old `buildSequence.js`.
- fail-proof (2026-11-28, memory guard patches on `cutdeck.commands.pieces._commit_free_gb`): the autouse 64.0 set to 2.0 turned 12 paste_pieces tests red; the refusal test's 2.0 set to 64.0 turned it red.
- live (2026-11-26, scratch `output/short-bench/short-bench.prproj`, log `output/short-bench/bench.jsonl`): route A (derive) 19.6 / 24.0 / 35.0 s and 6-8 top-level calls at N 5 / 20 / 40, route D (paste per piece) 43 / 172 / 411 s and 1+N calls; both exact against the plan; A and D render pixel-identical at all 80 piece edges (`output/short-bench/frames/edges.json`); `paste_pieces` (then `derive_short`) 40 pieces in 47.5 s, 0 missing, temporaries removed; a third `paste_from` into one target refused live.
- stale handles (2026-11-26, `output/short-bench/stale_exp.py tiny|control40 N [--no-reload]`, log `stale_exp.jsonl`): `node --test tests/cutdeck_control.test.cjs tests/cutdeck_driver.test.cjs tests/cutdeck_build_sequence.test.cjs` cover the fresh-fetch retry and the null-entry re-read; live, 6 of 6 two-piece reordered builds exact with one logged recovery in a settled session; in a storm (PREMIERE_FACTS "Panel writes right after another command's commits") builds still fail loudly and name every temporary left.

## Derive from a sequence: Make Subsequence, paste_from, arrange
- test: `python -m pytest tests/test_cutdeck_driver_commands.py -k "paste or subsequence or arrange" -q -p no:cacheprovider` and `node --test tests/cutdeck_control.test.cjs`
- fail-signal: failed
- fail-proof (2026-11-24): dropping the landing correction in `_paste_from` (`v_up = v_offset` without `- shift`) turned `test_paste_from_corrects_where_the_paste_landed_and_honours_v_offset` red; restored, green.
- arrange fail-proof (2026-11-24): dropping the lift of the old stretch from `arrange_steps` turned `test_arrange_plays_the_blocks_in_the_new_order_on_a_copy` red; restored, green.
- arrange live (2026-11-24, run `20261124-131438-arrange`): three pieces played 3, 1, 2 on a copy, read back exact with the cover's Scale 50, frames pixel-identical to the source.
- live (2026-11-24, runs `20261124-125650-subseq-probe`, `20261124-130315-paste-from`): Make Subsequence of 1-4 s kept every track, edges, Scale and Gaussian Blur, frame pixel-identical to its parent, one Undo removes it; `paste_from` put that range into another sequence at 3 s with `v_offset` 1, read back frame-exact with the blur and Scale, park cleaned, piece deleted. Design: docs/DERIVE_FROM_SEQUENCE.md.

## Question pieces from the user's split (label colours)
- test: `python -m pytest tests/test_split_pieces.py tests/test_prproj_reader.py -q -p no:cacheprovider`
- fail-signal: failed
- fail-proof (2026-11-24): a wrong label pattern in `cutdeck/prproj_reader.py` (`LabelColorX`) turned `test_a_clip_label_colour_is_read_as_its_slot` red; restored, green.
- real (2026-11-24, offline): `python -m cutdeck.split_pieces` on 20261123 `Editing` gave the 22 V2 pieces with their colours and opening words in 1.4 s; 20261120 `Edit` gave 15.

- test: `python -m pytest tests/test_cutdeck_timeline_transcript.py tests/test_cutdeck_word_cut.py -q -p no:cacheprovider`
- fail-signal: failed
- fail-proof (2026-11-22): dropped `- clip.in_` from the mapping in cutdeck/timeline_transcript.py (3 red); widened the sound threshold in `tighten` (1 red); cut at the word edges instead of in the pauses in cutdeck/word_cut.py (1 red); each restored.
- fail-proof (2026-11-22, PR 117 gaps): before the fix, 6 tests went red: a cache hit did not make its transcript the one read (test_service), `mark_transcript_chosen` / `transcript_scripts` missing, no other-language note, a store made before `job.chosen_at` crashed `source_words`, and the word tools dropped the transcript's warnings. Green after; full pytest 1,357 passed (the 8 `test_text_box` failures also fail with the change stashed).
- real store (a copy of `transcriber.db`, offline from the saved `listen 50fps (scratch)` A5): job 89 (English) read with a note naming Thai job 86; `transcribe(language="th")` hit the cache and the next read was job 86 with a note naming `language="en"`; `transcribe(language="en")` hit the cache and the read was job 87. No ASR ran. Then on the real store through the helper's `transcribe` (a second helper on port 7899, Premiere closed) and the real offline CLI: `th` -> job 86 with the warning, `auto` -> job 89 again; 90 jobs before and after.
- live (2026-11-22, runs `20261122-004515-timeline-listen`, `20261122-013033-timeline-listen-final`, `20261122-015758-short-placed`, `20261122-020524-real-sequences`): `timeline_transcript` on a 96-min sequence, 119- and 1,653-clip rough cuts (~2 s), speed 200%/50%, two sources on two tracks; fresh transcripts of the cut audio sit a median 3 ms / -13 ms from the mapped words; Rough Cut from mapped transcripts gave identical cut lists, and on a never-transcribed source it transcribed the source once; `plan_pieces` + `build_sequence` made a reordered Short with 0 cuts in sound; `keep_words` kept 2 phrases on a 7-track copy (every track kept, 0 cuts in sound); the planner's 60 ms pad beats 120 ms on the owner's two independent cuts (16 vs 7 of 46 and 31 vs 18 of 104 edges within a frame; scripts/timeline_listen/calibrate_edges.py); `keep_words` across rough-cut joins kept every track; `cut_words` removed 3 fillers (said 3 -> 0, no new cut in sound). Phrases in continuous speech (no pause) are cut at the word boundary and reported as cuts in sound. Report: docs/TIMELINE_LISTEN.md.
- perf (2026-11-23, ffprobe stream count cached per process by path+size+mtime): `test_audio_streams_are_probed_once_per_file_version` red on the old code (ffprobe ran on every build), green after; a replaced file is probed again and its new count returned. Offline A/B (`output/perf/2026-11-23-cutdeck-profile/tt_ab.py 26ca379`) on the saved `20261122-004515-timeline-listen/31-read_timeline-full-clips.json` (8,878 tightened words, 9,045 untightened; 1 source; real store; Python 3.13.4), 6 alternating blocks of 5 warm builds each, two runs: old median 309 / 299 ms (296-477 / 294-339), new 212 / 208 ms (206-233 / 203-228), identical output. First build in a process still pays one ffprobe (4,816 ms with a cold level decode, 482 ms with levels cached). `build()` runs in the helper process (`driver_commands`), so the cache lasts the helper's life. Not checked live through the helper.

## Clean speech (fillers, repeats, restarts) on a copy
- test: `python -m pytest tests/test_cutdeck_speech_clean.py -q -p no:cacheprovider`
- fail-signal: failed
- fail-proof (2026-11-25): the no-pause guard in `cutdeck/speech_clean.py` `plan` switched off (1 red); the restart rule without its same-start check (2 red); adjacent findings not merged (1 red); each restored, green.
- vs the owner (2026-11-25, offline): on the LV GP 2026 rough cut, of the findings whose neighbouring lines the owner kept in their final `yt`, they had cut 2 of 14 fillers and 2 of 13 restarts by hand. So restarts are marked by default (`cut_restarts` cuts them). Whether the kept ones were wanted or just too slow to cut by hand is not known.
- offline (2026-11-25) on the saved `yt` with its audio levels: found 14 fillers, 10 restarts, 7 repeats, 2 near restarts; with every cut kind on, the audio guard left 14 cuts (8 fillers skipped and 9 findings turned into markers for having no pause), and no kept piece under 10 frames between cuts.
- live (2026-11-25, `apply: false` only) on the open HKS `2 FACEBOOK D1 (agent v2)`: 1 restart found ("พ่อ / พ่อผมก็เสียไปแล้ว"), no pause to cut in, so marked..
- live (2026-11-26, `apply: true`, defaults) on the LV `yt`: 7 cuts (6 fillers, 1 repeat), 4.1 s removed on every track (V1-3, A1-6 all end at 1719.83 s, was 1723.93), 18 markers, 8 fillers skipped, `new_cuts_in_sound` empty. Each of the 18 markers read back on the copy's transcript lands on its own words. Copy: `yt clean speech (Claude)` in Rough Cuts. The copy's `end_ticks`/`out_ticks` keep the parent's value.

- markers (2026-11-26): `cut_copy` (and every native cut) moves the copy's markers back with the cuts and removes one inside a cut. Test `markers on the copy move back with the cuts` in `tests/cutdeck_native_cut.test.cjs`; fail-proof: red before the fix (markers stayed put). Live: a scratch cut of `yt clean speech v2 (Claude)`, 8 of 8 markers at the expected times, the one in a cut removed; scratch copy deleted.

## CutDeck panel (UXP)
- test: `node --test tests/*.cjs`
- test: `node tools/adobe/check-api.mjs`
- test: `python tools/adobe/check_routes.py` (every `driver_commands.py` command has a LIVE row in PREMIERE_FACTS "Route proof per command"; no off-limits route)
- fail-signal: # fail 1
- fail-proof (2026-11-26, route proof; tests/cutdeck_route_proof.test.cjs): two commands added to `cutdeck/driver_commands.py`, one unproven and one taking `first_party_mcp` through `localhost:3111`, turned the real-table test red with both named (no row; route off limits; code reaches first-party scripting); file restored to the same sha, 3/3 green.
- fail-proof (2026-11-21, general control; tests/cutdeck_control.test.cjs): each went red on its own and was restored, 8/8 green: findClip matched any clip on the track instead of the one starting at the id's ticks (2 red); remove used VIDEO for audio clips (1 red); select_clips skipped setSelection (1 red). Validators: tests/test_cutdeck_driver_commands.py `test_control_commands_check_ids_ticks_and_ops`. Not yet run in Premiere (docs/PREMIERE_CONTROL_MAP.md).
- fail-proof: changed the track-index guard in uxp/cutdeck/transform/frameBounds.js, cutdeck_frame_bounds.test.cjs went red; also made clip-underneath start exclusive and end inclusive, the frame-finished check accept a first non-zero size or a repeated null, and the playhead start check exclusive, cutdeck_frame_bounds_edges.test.cjs went red on each (the underneath start boundary and the size-stability check had stayed green before), reverted
- fail-proof (2026-10-19, per-text-layer bounds): removed the hide-other-text write in `measureTextLayer` (uxp/cutdeck/transform/frameBounds.js); 5 tests in cutdeck_transform_edit.test.cjs went red; restored, 696/696 green. Live 2026-10-19: both text layers of a 2-text Graphic aligned left alone, each measured with the other hidden (PREMIERE_FACTS row "Measuring ONE text layer").
- fail-proof: stashed the alignPanel.js/panel.js fixes, cutdeck_input_commit.test.cjs went red on both tests (bad frame count stayed in the box; Enter committed twice), restored
- fail-proof: inverted the routesDiffer comparison in uxp/cutdeck/layoutProbe.js, cutdeck_layout_probe.test.cjs went red on the text-probe differ case, reverted
- fail-proof (2026-10-26, one panel, four tabs; tests/cutdeck_one_panel.test.cjs): each went red on its own and was restored, 726/726 green: dropped the `isMounted` tab gate in features/align.js (the poll read Premiere on the Cut tab); raised the frame drawing's height cap to 300 (9:16 drawn too tall); let the fx block reset include disabled rows; never cleared the busy-tab dot; gave `#tab-align` a `data-act` (busy would disable it); laid the frame out while its width is 0. Not yet run in Premiere (plan step 8).
- fail-proof (2026-10-26, poll cost; tests/cutdeck_align_poll_rate.test.cjs): made the idle read keep 1 s instead of doubling to 4 s while unchanged in uxp/cutdeck/features/align.js; both poll-rate tests went red; restored, 729/729 green. The poll and its Premiere listeners now start and stop with the Transform/Align tab (cutdeck_align_panel.test.cjs pins it). Not yet run in Premiere.
- fail-proof (2026-11-22, PR 115 gaps): before the fix, cutdeck_transform_edit.test.cjs "an edit plans from Premiere's values" went red (Position x 0.1920 vs 0.1667, the stale rotation 7 that moved the picture live in run `20261122-000256-maintain-timeline`) and cutdeck_driver.test.cjs "cut_copy refuses a result_name already in the project" went red; both green with edits reading fresh (`forceRefresh` in uxp/cutdeck/transform/edit.js) and the name check in features/driver.js, 797/797. Live after a Premiere restart (run `20261122-073257-pr115-gaps`): rotate + Edit > Undo + anchor top-left wrote [0, 0] with the frame unchanged, cut_copy refused an existing name, crop/opacity/align group took effect and undid.
- fail-proof (2026-10-26, playback; tests/cutdeck_align_poll_rate.test.cjs): disabled the playhead-moved skip in `pollAlignTransform` (uxp/cutdeck/features/align.js); the no-reads-during-playback test went red; restored, 730/730 green. Not yet run in Premiere.

## Camera cuts (any footage)
- path: cutdeck/camera_cuts.py (shared with cutdeck/hks_cutpoints.py), helper job `camera_cuts`, `Backend().camera_cuts`
- test: `python -m pytest tests/test_camera_cuts.py tests/test_camera_cuts_job.py tests/test_hks_cutpoints.py tests/test_analysis_cache.py -q -p no:cacheprovider`
- fail-signal: AssertionError
- fail-proof: dropped the `same_shot` test from `camera_frames`, the punch-in test went red; DISSOLVE_FIT 0.5 turned the pan/lighting test red and 0.02 the dissolve test; DISSOLVE_MAX_CORR 1.01 turned 8 tests red; removing the hard-cut check on fades turned test_a_hard_cut_to_black_is_one_change_not_also_a_fade red; removing the two-shots check on fades turned test_a_blink_to_black_on_one_shot_is_not_a_change red; each reverted, file identical to backup. Lowering FULL_FRAME to 0.01 stays green (the overlay test is also caught by `same_shot`)
- live: `python -m cutdeck.camera_cuts <video>` (2026-11-30). HKS highlight (6.4 min, 25 fps): 71 hard cuts, 0 dissolves, 1 cut to black; 8 sampled cuts real by eye. ATTENDAY_ONLINE_OA251166.mp4 (40 min variety show, 25 fps): scan 109 s, hard cuts 97 s, dissolves+fades+flashes 9 s; final run 451 cuts, 13 dissolves, 3 fades, 50 flashes; 17 of 18 first-pass dissolves/fades real by eye (one lighting change on one shot), 23 of 23 sampled flashes real, the 3 logo blinks to black dropped by the two-shots check; a frame-by-frame scrub of 7400-8300 found all 3 dissolves and 3 hard cuts, and missed a logo sting and a hard cut inside the framed-window layout

## HKS video caches from one decode
- path: cutdeck/hks_prime.py (scan in cutdeck/camera_cuts.py, layout in cutdeck/hks_layout.py, clock in cutdeck/hks_audit.py)
- test: `python -m pytest tests/test_hks_prime.py tests/test_camera_cuts.py -q -p no:cacheprovider`
- fail-signal: AssertionError
- fail-proof (2026-11-30): dropped the previous-frame copy between scan batches, test_the_batched_scan_writes_the_per_frame_scans_bytes[1] and [7] went red; gave the prime's layout output its own `scale=320:180` (default scaler) instead of LAYOUT_ARGS, test_primed_caches_are_the_detectors_own_bytes went red; let scan save after a failed decode, test_a_failed_decode_caches_nothing went red (through ffprobe on the broken file, not through a stored cache); printed the file name with plain `print`, test_the_cli_prints_a_thai_file_name went red (a real Thai path crashed the CLI on cp1252 before `safe_print`); each reverted, files identical to backup
- live: `python -m cutdeck.hks_prime <day folder | file>` (2026-11-30), every cache byte-compared with the detectors run alone: 20261126 (2 h 08 m 720p) 131 s vs ~320 s; 20261112 (5) (1080i field-coded) 12 s vs 32 s; 20261112 (3) (1080p) 27 s vs 61 s. The batched scan alone: 282 s -> 114-125 s on 20261126, byte-identical

## Topic Cut
- test: `python -m pytest tests/test_cutdeck_topic_layout.py tests/test_cutdeck_topic_speakers.py -q -p no:cacheprovider`
- fail-signal: AssertionError
- fail-proof: set BLUE_FRAME_MIN to 0.99 and to 0.05 in cutdeck/topic_layout.py, test_top_edge_mostly_blue_is_clip / test_top_edge_mostly_not_blue_is_studio went red (the first version of the tests stayed green under 0.99 because its edges were 100% blue; fixed before use); in cutdeck/topic_speakers.py, made turns merge across a pause and set the smoothing reach to 0, test_a_pause_starts_a_new_turn_even_for_the_same_speaker and test_smoothing_removes_a_single_outlier went red; reverted, files identical to backup

## HKS episode pipeline (projects/hks/build-plan.md)
- path: cutdeck/hks_*.py
- oracle: projects/hks/build-plan.md
- test: `python -m pytest tests/test_hks_assemble.py tests/test_hks_bleep.py tests/test_hks_breaks.py tests/test_hks_covers.py tests/test_hks_day.py tests/test_hks_draft.py tests/test_hks_episode.py tests/test_hks_finish.py tests/test_hks_judge.py tests/test_hks_tighten.py tests/test_hks_turns.py tests/test_hks_versions.py -q -p no:cacheprovider`
- fail-signal: AssertionError
- fail-proof: in cutdeck/hks_judge.py kept_runs, made a run join across hidden content (`if False:`), test_kept_lines_join_unless_hidden_content_lies_between went red; in cutdeck/hks_bleep.py dropped the `(?!ว)` guards, test_compounds_are_not_swears went red; reverted, `git diff` empty

## HKS handover gates and rule registry
- path: cutdeck/commands/hks.py, cutdeck/hks_enforce.py, cutdeck/hks_gate_store.py, cutdeck/hks_registry.py, uxp/cutdeck/features/hks.js, projects/hks/registry/
- oracle: projects/hks/gates/redesign-20261126.md
- test: `python -m pytest tests/test_hks_enforce.py tests/test_hks_gate_store.py tests/test_hks_registry.py tests/test_hks_gates.py -q -p no:cacheprovider` and `node --test tests/cutdeck_feature_hks.test.cjs`
- fail-signal: AssertionError
- live: `cdv.py call hks_handover '{"sequence":"<guid>","body_from":<s>}'` then `cdv.py call hks_status '{}'` on a copied day project (run 20261126-163421-hks-gates)

## Blind spots
- SRT placement in live Premiere is manual: `python -m tools.srt_roundtrip make DIR --fps N`, drag the file onto a test sequence (Subtitle, Source timecode), then `python -m tools.srt_roundtrip check FILE.srt` reads the captions back through the panel's Caption Timing probe.
- No real run of the pipeline: nothing here transcribes real audio on GPU. `transcribe.pipeline.run` on a real file and `transcribe.eval.harness` on the gold set are manual.
- CutDeck panel checks run against `tests/fakes/premiere.cjs`, not live Premiere; real-host behaviour is only in docs/PREMIERE_FACTS.md.
- Panel fail-proof includes the historical cases above and the Rough Cut source guard
  (verification/rough-cut-retirement-evidence.md); coverage is not exhaustive.
- Live Premiere is opt-in, not part of `verify.py run`. Before releasing CutDeck: start the helper (`python -m cutdeck.helper`), open a sequence with In/Out marks and the CutDeck panel, check with `python -m cutdeck.live_check`, then run `python -m pytest tests/test_cutdeck_live_premiere.py --live -m live -v` (add `--live-edit` only if you accept the selected clips being edited). It fails, never skips, if any piece is missing.
- Live run 2026-09-28 (`2 FACEBOOK D1`, nothing selected): 8/8 passed. With nothing selected the four transform/anchor/align/distribute tests only proved the "Select a clip" refusal, so their success path on real clips is still unproven.
- The offline mode of those tests runs the real panel driver against the fake Premiere with nothing selected, so the success path of transform/anchor/align/distribute on a real selection is only proven by the live run.
- HKS episode pipeline: the unit tests use synthetic data; the real-data checks need G:\Me\Works and the caches: `python -m cutdeck.<module> --all G:\Me\Works --check` for hks_episode, hks_breaks, hks_layout, hks_rough, hks_tighten, hks_covers, hks_draft, hks_finish, hks_bleep, hks_versions (`--holdout` once per change, never tuned on). The judge answers they read are under `test_projects/hks_judge/<day>/` (gitignored). No draft has been built in live Premiere. The day command (`python -m cutdeck.hks_day "<day folder>"`) runs the judges through headless `claude -p` and puts markers in live Premiere; its tests fake both.
- Topic Cut: the two real-episode tests are opt-in (about 2 minutes together, over the runner's 120 s limit): `TOPIC_CUT_REAL=1 python -m pytest tests/test_cutdeck_topic_layout.py tests/test_cutdeck_topic_speakers.py -q -p no:cacheprovider`. They need the 4.5 GB `HKS Facebook 290969 Full.mp4`; the speaker one also needs speechbrain and a GPU. Run them before changing the layout or speaker modules. Their accuracy floors (layout 93%, speaker host/guest 85% / 15%) come from labels made by eye and a threshold tuned on the same frames, so they are optimistic. The topic-start judgement itself (which host run opens a new topic) is not code and has no check; its answer key is `tests/data/topic_cut_starts_hks290969.json`.

## Outcome harvest (tools/harvest.py, issue #256)
- test: `python -m pytest tests/test_harvest.py tests/test_caption_gold.py -q -p no:cacheprovider`
- live: `PYTHONIOENCODING=utf-8 python tools/harvest.py --root G:\Me\Works --root E:\Me\2.Tasks` twice; the second run prints `0 new`, `0 scored` and `gold: 0 folders written`
- fail-signal: AssertionError
- fail-proof (2026-11-30): made snapshot() copy every save on every run, test_snapshot_copies_each_save_once went red; made add_outcome a plain INSERT, test_outcome_rows_are_unique went red; reverted
