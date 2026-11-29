# Pass 3 evidence: Python n-z CutDeck, HKS and prproj tests

Baseline kill matrix at `e6ae80a`: 4410 mutants over
66 product files (every file these tests cover except six shared ones listed in the PR),
3234 killed. Rerun at the head: the 1391 mutants any deleted or table-driven test
killed, with the head's coverage; 1389 still killed, lost:
none. The other 2 (`cutdeck/rules.py:582:Constant:208`, `transcribe/timebase.py:29:Constant:2`)
were false kills in the loaded baseline run: run alone at `e6ae80a` no test kills them, so they
count as survivors before and after. Five more first came back unkilled from the 12-way parallel
head rerun and are killed when run alone at the head (`lost_recheck`).

Survivor recheck (`survivor_recheck`): the 674 baseline survivors in functions a deleted test
covered, rerun 6-way at `e6ae80a`. 16 are killed there (the loaded baseline missed them, or the
killer had a space in its id). Every one has a kept in-scope killer, and all 16 are killed at the
head. With them the baseline killed set is 3250, and the head kills every one of the 1405 baseline
kills it reran. The remaining 502 baseline survivors are in functions no deleted test covered.

| Count | Before (`e6ae80a`) | After (head) |
| --- | --- | --- |
| Mutants killed | 3250 | 3250: 1405 rerun and killed, 1845 whose killers were all kept and unchanged |

The baseline ran sharded across scratch copies (`shard.py`: the same operators, site numbering
and test selection as `tools/debloat/mutants.py`, one slice of a file's sites per copy). The head
rerun (`pick.py`) mutates the same sites, numbered from the baseline coverage, and runs the tests
the head's coverage names. Kills of the parametrized tests whose ids hold a space were not
counted in the baseline (fixed in `mutants.py` since); none of them was deleted.

The full matrices are in `p3-python-nz-hks.json`: `killed_before`, `survived_before`,
`matrix_before_in_scope_killers` (baseline mutant -> in-scope killers), `rerun_at_head` (mutant ->
killers at the head), and `deleted` (each deleted test -> each mutant it killed -> the kept tests that
also kill it).

Kept after review: `tests/test_hks_registry.py::test_a_broken_entry_fails` (5 cases) is the
negative control for the test-local `problems()` validator, which no mutation run reaches, so the
rule that every function a deleted test covers was mutated did not hold for it. With `problems()`
weakened to `return []`, its 5 cases fail and `test_registry_is_valid` still passes. It is restored
exactly as at `e6ae80a`, with its helpers.

| Deleted test | Lines | Mutants it killed | Kept tests that kill them (top two) |
| --- | --- | --- | --- |
| `test_cutdeck_phase0.test_correction_reason_optional` | 24 | 18 | `test_plan_store_roundtrip_preserves_is_vfr`, `test_propose_for_job_end_to_end` |
| `test_cutdeck_phase0.test_drop_tokens_over_silence` | 21 | 8 | `test_drop_tokens_over_silence_confidence_gate_rescues_disagreeing_vad` |
| `test_cutdeck_phase0.test_media_timebase_roundtrip` | 18 | 19 | `test_propose_for_job_end_to_end`, `test_plan_store_roundtrip_preserves_is_vfr` |
| `test_cutdeck_phase0.test_speech_span_persistence_roundtrip` | 23 | 19 | `test_propose_for_job_end_to_end`, `test_source_words_names_a_transcript_in_the_other_language` |
| `test_cutdeck_phase1.test_determinism_byte_identical_plan` | 11 | 36 | `test_silence_only_removal_matches_hand_computed_regions`, `test_empty_words_still_degrade_with_warning` |
| `test_cutdeck_phase1.test_filler_off_by_default` | 5 | 18 | `test_min_clip_merge_absorbs_short_island_toward_longer_neighbor`, `test_min_clip_merge_drops_short_island_between_two_long_silences` |
| `test_cutdeck_phase1.test_filler_old_path_with_tokens_only_cuts_nothing_and_warns` | 7 | 21 | `test_words_keep_fillers_enabled_and_cut_the_filler`, `test_min_clip_merge_drops_short_island_between_two_long_silences` |
| `test_cutdeck_phase1.test_min_clip_does_not_fire_when_disabled` | 6 | 34 | `test_aggressive_cut_keeps_40ms_pre_60ms_post_and_never_cuts_under_150ms`, `test_min_clip_merge_absorbs_short_island_toward_longer_neighbor` |
| `test_cutdeck_phase1.test_padding_consuming_whole_silence_yields_no_cut` | 6 | 19 | `test_min_clip_merge_absorbs_short_island_toward_longer_neighbor`, `test_min_clip_merge_drops_short_island_between_two_long_silences` |
| `test_cutdeck_phase1.test_plan_json_roundtrip` | 8 | 38 | `test_plan_store_roundtrip_preserves_is_vfr`, `test_plan_from_dict_defaults_is_vfr_false_for_legacy_json` |
| `test_cutdeck_phase1.test_plan_json_roundtrip_preserves_is_vfr` | 16 | 38 | `test_plan_store_roundtrip_preserves_is_vfr`, `test_plan_from_dict_defaults_is_vfr_false_for_legacy_json` |
| `test_cutdeck_phase1.test_plan_store_roundtrip` | 17 | 62 | `test_plan_store_roundtrip_preserves_is_vfr`, `test_propose_for_job_end_to_end` |
| `test_cutdeck_phase1.test_segment_splits_on_gap` | 10 | 12 | `test_segment_splits_on_vad_silence_within_subgap_window`, `test_segment_mode_short_gap_between_segments_stays_pace` |
| `test_cutdeck_phase1.test_short_silence_is_pace_not_cut` | 6 | 22 | `test_silence_only_removal_matches_hand_computed_regions`, `test_analyze_returns_the_pause_cut_without_a_cli_or_xml` |
| `test_cutdeck_phase1.test_silence_cut_shrunk_by_padding_no_overlap` | 17 | 34 | `test_silence_only_removal_matches_hand_computed_regions`, `test_min_clip_merge_absorbs_short_island_toward_longer_neighbor` |
| `test_cutdeck_phase2.test_assert_contiguous_exhaustive_unaffected_by_blade` | 7 | 10 | `test_plan_from_dict_defaults_is_vfr_false_for_legacy_json`, `test_plan_store_roundtrip_preserves_is_vfr` |
| `test_cutdeck_phase2.test_filler_cut_on_word_timeline_isolates_exactly_the_filler_word` | 10 | 28 | `test_words_keep_fillers_enabled_and_cut_the_filler`, `test_min_clip_merge_drops_short_island_between_two_long_silences` |
| `test_cutdeck_phase2.test_filler_disabled_returns_nothing_without_touching_words` | 5 | 1 | `test_min_clip_merge_absorbs_short_island_toward_longer_neighbor`, `test_min_clip_merge_caps_cumulative_chained_dissolves` |
| `test_cutdeck_phase2.test_old_plan_json_without_blade_key_defaults_to_vad` | 11 | 2 | `test_plan_from_dict_defaults_is_vfr_false_for_legacy_json`, `test_plan_store_roundtrip_preserves_is_vfr` |
| `test_cutdeck_phase2.test_plan_roundtrips_both_blade_kinds` | 13 | 16 | `test_plan_store_roundtrip_preserves_is_vfr`, `test_plan_from_dict_defaults_is_vfr_false_for_legacy_json` |
| `test_cutdeck_phase2.test_repeat_cuts_determinism` | 7 | 12 | `test_repeat_cuts_wired_through_build_cut_spans`, `test_segment_mode_still_honors_repeat_cuts` |
| `test_cutdeck_phase2.test_repeat_cuts_disabled_by_default` | 5 | 2 | `test_repeat_cuts_multi_word_ngram_keeps_last`, `test_repeat_cuts_wired_through_build_cut_spans` |
| `test_cutdeck_phase2.test_repeat_cuts_gap_too_large_is_not_a_repeat` | 5 | 9 | `test_repeat_cuts_wired_through_build_cut_spans`, `test_segment_mode_still_honors_repeat_cuts` |
| `test_cutdeck_phase2.test_repeat_cuts_keeps_last_of_triple_repeat` | 13 | 26 | `test_repeat_cuts_wired_through_build_cut_spans`, `test_segment_mode_still_honors_repeat_cuts` |
| `test_cutdeck_phase2.test_repeat_cuts_never_crosses_segment_boundary` | 8 | 4 | `test_repeat_cuts_mai_yamok_is_not_a_repeat`, `test_repeat_cuts_multi_word_ngram_keeps_last` |
| `test_cutdeck_phase4.test_interval_mode_is_still_the_default_and_unaffected` | 7 | 34 | `test_silence_only_removal_matches_hand_computed_regions`, `test_min_clip_merge_absorbs_short_island_toward_longer_neighbor` |
| `test_cutdeck_phase4.test_label_segments_empty_input` | 2 | 1 | `test_segment_mode_contiguous_exhaustive_and_deterministic`, `test_segment_mode_keeps_short_real_word_islands_standalone_no_merge` |
| `test_cutdeck_phase4.test_label_segments_keeps_every_segment_for_now` | 7 | 6 | `test_segment_mode_keeps_short_real_word_islands_standalone_no_merge`, `test_segment_mode_short_gap_between_segments_stays_pace` |
| `test_cutdeck_phase4.test_rough_cut_mode_defaults_to_interval` | 3 | 2 | `test_real_vad_keeps_held_vowel`, `test_vad_finding_nothing_still_keeps_all_audible_sound` |
| `test_cutdeck_phase4.test_rough_cut_mode_read_from_yaml` | 3 | 4 | `test_real_vad_keeps_held_vowel`, `test_vad_finding_nothing_still_keeps_all_audible_sound` |
| `test_cutdeck_phase4.test_segment_mode_drops_tokenless_blip_between_two_long_silences` | 19 | 27 | `test_segment_mode_keeps_short_real_word_islands_standalone_no_merge`, `test_segment_mode_short_gap_between_segments_stays_pace` |
| `test_cutdeck_phase4.test_segment_mode_keep_span_always_backed_by_a_segment` | 20 | 19 | `test_segment_mode_keeps_short_real_word_islands_standalone_no_merge`, `test_segment_mode_contiguous_exhaustive_and_deterministic` |
| `test_cutdeck_phase4.test_segment_mode_never_chains_dissolves_because_it_never_dissolves` | 23 | 28 | `test_segment_mode_keeps_short_real_word_islands_standalone_no_merge`, `test_segment_mode_short_gap_between_segments_stays_pace` |
| `test_cutdeck_phase5.test_adaptive_floor_never_drops_below_min_silence_ms` | 4 | 1 | `test_adaptive_bimodal_threshold_lands_between_the_two_modes`, `test_adaptive_uniform_gaps_cuts_no_more_than_fixed_mode` |
| `test_cutdeck_phase5.test_adaptive_off_is_byte_identical_to_today` | 9 | 17 | `test_min_clip_merge_absorbs_short_island_toward_longer_neighbor`, `test_min_clip_merge_caps_cumulative_chained_dissolves` |
| `test_cutdeck_phase5.test_nonspeech_cuts_cuts_tokenless_speech_span_above_threshold` | 5 | 6 | `test_nonspeech_cuts_wired_into_build_cut_spans_interval_mode`, `test_nonspeech_cuts_wired_into_build_cut_spans_segment_mode` |
| `test_cutdeck_phase5.test_nonspeech_cuts_leaves_span_below_threshold` | 4 | 2 | `test_nonspeech_cuts_wired_into_build_cut_spans_interval_mode`, `test_nonspeech_cuts_wired_into_build_cut_spans_segment_mode` |
| `test_cutdeck_phase5.test_nonspeech_cuts_off_by_default` | 5 | 3 | `test_min_clip_merge_absorbs_short_island_toward_longer_neighbor`, `test_min_clip_merge_drops_short_island_between_two_long_silences` |
| `test_cutdeck_phase6.test_build_cut_spans_folds_in_label_cuts` | 9 | 26 | `test_min_clip_merge_drops_short_island_between_two_long_silences`, `test_min_clip_merge_preserves_short_islands_with_real_tokens` |
| `test_cutdeck_phase6.test_build_cut_spans_labels_none_is_byte_identical_to_omitted` | 7 | 17 | `test_min_clip_merge_absorbs_short_island_toward_longer_neighbor`, `test_min_clip_merge_drops_short_island_between_two_long_silences` |
| `test_cutdeck_phase6.test_classify_cluster_never_receives_timestamps_in_payload` | 11 | 3 | `test_label_takes_false_start_pattern`, `test_label_takes_marker_resolves_lookback_window_via_llm` |
| `test_cutdeck_phase6.test_find_false_start_pairs_matches_short_then_longer_echo` | 9 | 8 | `test_label_takes_false_start_pattern`, `test_label_takes_marker_resolves_lookback_window_via_llm` |
| `test_cutdeck_phase6.test_find_false_start_pairs_skips_when_first_not_short` | 7 | 3 | `test_label_takes_false_start_pattern`, `test_label_takes_marker_resolves_lookback_window_via_llm` |
| `test_cutdeck_phase6.test_find_repeat_take_clusters_ignores_dissimilar_segments` | 7 | 4 | `test_find_repeat_take_clusters_groups_near_duplicates`, `test_label_takes_marker_resolves_lookback_window_via_llm` |
| `test_cutdeck_phase6.test_label_takes_duplicate_take_fixture_keeps_exactly_the_last_take` | 21 | 21 | `test_label_takes_false_start_pattern`, `test_label_takes_marker_resolves_lookback_window_via_llm` |
| `test_cutdeck_phase6.test_label_takes_off_by_default_is_all_keep` | 8 | 1 | `test_label_takes_marker_hit_stays_keep_when_llm_off_even_with_llm_fn_supplied` |
| `test_cutdeck_phase6.test_retake_marker_segments_empty_when_no_markers_configured` | 4 | 1 | `test_label_takes_false_start_pattern` |
| `test_cutdeck_phase6.test_retake_marker_segments_no_false_positive` | 4 | 2 | `test_label_takes_marker_resolves_lookback_window_via_llm`, `test_retake_marker_segments_detects_marker_phrase` |
| `test_cutdeck_plan_sync_bridge.test_failure_is_reported_and_frees_the_slot` | 17 | 26 | `test_sync_holds_the_cpu_lane_not_the_gpu_lane`, `test_bad_request_is_refused_without_claiming_the_slot` |
| `test_cutdeck_plan_sync_bridge.test_places_clips_and_reports_progress` | 43 | 79 | `test_drift_is_flagged`, `test_chain_with_no_covering_clip` |
| `test_cutdeck_plan_sync_bridge.test_realistic_200_clip_request_fits_the_socket` | 32 | 28 | `test_sync_holds_the_cpu_lane_not_the_gpu_lane`, `test_bad_request_is_refused_without_claiming_the_slot` |
| `test_cutdeck_premiere.test_missing_source_media_fails_before_the_worker_starts` | 23 | 79 | `test_worker_failure_releases_single_job_slot`, `test_job_runs_existing_cli_once_and_returns_the_cut_list` |
| `test_cutdeck_premiere.test_real_fixture_audio_grouping` | 7 | 6 | `test_selected_stereo_track_maps_to_first_channel_of_correct_group`, `test_both_routes_pick_the_same_reference_track_and_clips` |
| `test_cutdeck_premiere.test_real_socket_handles_bad_input_and_reconnect` | 19 | 51 | `test_job_runs_existing_cli_once_and_returns_the_cut_list`, `test_worker_failure_releases_single_job_slot` |
| `test_cutdeck_premiere.test_scope_clips_the_plan_to_the_marked_range` | 2 | 11 | `test_analyze_returns_the_pause_cut_without_a_cli_or_xml`, `test_json_analysis_cuts_the_dialogue_pause_in_sequence_frames` |
| `test_cutdeck_premiere.test_scope_without_cuts_returns_an_empty_plan` | 2 | 10 | `test_analyze_returns_the_pause_cut_without_a_cli_or_xml`, `test_json_analysis_cuts_the_dialogue_pause_in_sequence_frames` |
| `test_cutdeck_premiere_ui.test_paste_attributes_boxes_read_from_the_dialog` | 5 | 1 | `test_ticked_box_is_told_from_an_empty_one` |
| `test_cutdeck_premiere_ui.test_window_wait_gives_the_last_grab_after_its_timeout` | 4 | 3 | `test_window_wait_returns_the_first_grab_that_is_ready` |
| `test_cutdeck_preview.test_all_keep_plan_reproduces_source_duration_within_one_gop` | 10 | 10 | `test_single_keep_span_copies_without_concat`, `test_plan_with_cuts_is_shorter_by_approximately_the_cut_total` |
| `test_cutdeck_preview.test_keep_ranges_ms_extracts_only_keep_spans` | 7 | 3 | `test_missing_ffmpeg_raises_clear_error_not_traceback`, `test_plan_with_cuts_is_shorter_by_approximately_the_cut_total` |
| `test_cutdeck_preview.test_reencode_is_frame_accurate` | 16 | 12 | `test_plan_with_cuts_is_shorter_by_approximately_the_cut_total`, `test_single_keep_span_copies_without_concat` |
| `test_cutdeck_sequence_json.test_the_live_range_check_accepts_the_panel_read` | 6 | 38 | `test_job_runs_existing_cli_once_and_returns_the_cut_list`, `test_worker_failure_releases_single_job_slot` |
| `test_cutdeck_sequence_json.test_the_real_export_and_the_panel_read_are_the_same_sequence` | 4 | 30 | `test_both_routes_pick_the_same_reference_track_and_clips`, `test_job_runs_existing_cli_once_and_returns_the_cut_list` |
| `test_cutdeck_sequence_mixdown.test_fillers_enabled_degrades_to_silence_only_with_warning` | 9 | 60 | `test_silence_only_removal_matches_hand_computed_regions`, `test_words_keep_fillers_enabled_and_cut_the_filler` |
| `test_cutdeck_sequence_mixdown.test_no_asr_engine_imported` | 9 | 45 | `test_empty_words_still_degrade_with_warning`, `test_silence_only_removal_matches_hand_computed_regions` |
| `test_cutdeck_sequence_mixdown.test_repeats_enabled_degrades_to_silence_only_with_warning` | 7 | 60 | `test_silence_only_removal_matches_hand_computed_regions`, `test_words_keep_fillers_enabled_and_cut_the_filler` |
| `test_cutdeck_sequence_mixdown.test_words_and_tokens_enable_repeat_cuts` | 14 | 84 | `test_words_keep_fillers_enabled_and_cut_the_filler`, `test_silence_only_removal_matches_hand_computed_regions` |
| `test_cutdeck_sequence_mixdown.test_words_without_filler_match_cut_nothing_extra` | 7 | 48 | `test_words_keep_fillers_enabled_and_cut_the_filler`, `test_silence_only_removal_matches_hand_computed_regions` |
| `test_cutdeck_sound_guard.test_aggressive_breath_and_sfx_preserved_without_vad` | 33 | 76 | `test_vad_finding_nothing_still_keeps_all_audible_sound`, `test_real_vad_keeps_held_vowel` |
| `test_cutdeck_sound_guard.test_held_vowel_is_never_cut_when_vad_misses_it` | 9 | 87 | `test_real_vad_keeps_held_vowel`, `test_vad_finding_nothing_still_keeps_all_audible_sound` |
| `test_cutdeck_sound_guard.test_sound_runs_ignore_clicks_and_keep_fading_tails` | 10 | 11 | `test_real_vad_keeps_held_vowel`, `test_vad_finding_nothing_still_keeps_all_audible_sound` |
| `test_cutdeck_speech_clean.test_a_restart_must_end_on_a_word_boundary` | 3 | 23 | `test_fillers_whole_line_and_at_line_start`, `test_lines_far_apart_are_not_restarts_and_retake_phrases_are_marked` |
| `test_cutdeck_srt_subtitles.test_upgrade_false_keeps_the_captions` | 9 | 30 | `test_upgrade_false_adds_beside_captions_already_there`, `test_command_without_track_restyles_where_upgrade_put_them` |
| `test_cutdeck_stacked_track_e2e.test_default_reference_is_the_switched_on_dialogue_track` | 6 | 46 | `test_a_retimed_reference_clip_is_refused_before_any_audio_is_read`, `test_a_mixdown_from_json_puts_the_audio_where_the_clip_sits` |
| `test_cutdeck_sync_plan.test_a_chance_coarse_peak_the_fine_match_refuses_is_unmatched` | 17 | 23 | `test_drift_is_flagged`, `test_no_drift_warning_when_clocks_agree` |
| `test_cutdeck_sync_plan.test_a_coarse_peak_the_fine_match_refuses_does_not_stop_later_pieces` | 20 | 46 | `test_drift_is_flagged`, `test_no_drift_warning_when_clocks_agree` |
| `test_cutdeck_sync_plan.test_audio_is_read_whole_only_at_the_coarse_rate` | 12 | 39 | `test_drift_is_flagged`, `test_repeated_sound_is_not_placed_at_a_guess` |
| `test_cutdeck_sync_plan.test_cameras_start_part_way_through` | 8 | 45 | `test_chain_with_no_covering_clip`, `test_recorder_split_into_files` |
| `test_cutdeck_sync_plan.test_no_audio_silent_and_unrelated_clips_go_to_the_back` | 17 | 49 | `test_recorder_split_into_files`, `test_repeated_sound_is_not_placed_at_a_guess` |
| `test_cutdeck_sync_plan.test_overlap_that_opens_on_minutes_of_silence_still_syncs` | 7 | 44 | `test_drift_is_flagged`, `test_no_drift_warning_when_clocks_agree` |
| `test_cutdeck_sync_plan.test_overlap_that_opens_on_silence_still_syncs` | 7 | 46 | `test_drift_is_flagged`, `test_repeated_sound_is_not_placed_at_a_guess` |
| `test_cutdeck_sync_plan.test_separate_sessions_in_timeline_order` | 14 | 50 | `test_recorder_split_into_files`, `test_repeated_sound_is_not_placed_at_a_guess` |
| `test_cutdeck_sync_plan.test_unmatched_reason_names_the_gate_that_refused` | 7 | 24 | `test_repeated_sound_is_not_placed_at_a_guess`, `test_unmatched_reason_names_a_fine_match_that_could_not_confirm` |
| `test_cutdeck_sync_plan.test_unplaced_clips_follow_a_visible_gap_spaced_by_their_whole_file` | 12 | 49 | `test_recorder_split_into_files`, `test_repeated_sound_is_not_placed_at_a_guess` |
| `test_cutdeck_text_document.test_edit_and_encode` | 9 | 53 | `test_round_trip`, `test_unmapped_slot_is_refused` |
| `test_cutdeck_text_document.test_field_meanings_from_panel_saves` | 24 | 32 | `test_round_trip`, `test_unmapped_slot_is_refused` |
| `test_cutdeck_timeline_transcript.test_cue_split_by_a_cut_becomes_two_lines_and_cut_away_words_are_gone` | 5 | 41 | `test_reorder_maps_each_piece_to_its_place`, `test_corrections_replace_a_cues_words_and_mark_the_line` |
| `test_cutdeck_timeline_transcript.test_edge_in_a_pause_inside_an_engine_word_is_not_a_bad_cut` | 14 | 59 | `test_cut_into_an_onset_the_engine_timed_late_is_flagged`, `test_clipped_flag_needs_sound_at_the_edge_when_levels_are_known` |
| `test_cutdeck_timeline_transcript.test_join_words_keeps_the_space_before_a_quote` | 4 | 7 | `test_corrections_replace_a_cues_words_and_mark_the_line`, `test_join_words_writes_english_as_english` |
| `test_cutdeck_timeline_transcript.test_latest_transcript_job_any_engine` | 13 | 18 | `test_source_words_names_a_transcript_in_the_other_language`, `test_source_words_reads_a_store_made_before_chosen_at` |
| `test_cutdeck_timeline_transcript.test_same_source_twice` | 5 | 46 | `test_paging_range_and_full_file`, `test_timeline_from_a_saved_project_maps_like_the_live_read` |
| `test_cutdeck_timeline_transcript.test_speed_changed_clip_maps_through_premieres_scaled_in_out` | 8 | 47 | `test_corrections_replace_a_cues_words_and_mark_the_line`, `test_reorder_maps_each_piece_to_its_place` |
| `test_cutdeck_timeline_transcript.test_the_transcript_last_asked_for_wins_over_a_newer_one` | 12 | 21 | `test_source_words_names_a_transcript_in_the_other_language`, `test_source_words_reads_a_store_made_before_chosen_at` |
| `test_cutdeck_timeline_transcript.test_tighten_keeps_exact_times_where_an_edge_does_not_move` | 7 | 5 | `test_tighten_pulls_word_edges_in_to_the_sound`, `test_tighten_grows_an_edge_into_the_pause_to_meet_sound_the_engine_left_out` |
| `test_cutdeck_timeline_transcript.test_tolerance_ignores_a_cut_inside_word_timing_noise` | 5 | 42 | `test_cut_through_a_word_is_flagged_and_reported`, `test_reorder_maps_each_piece_to_its_place` |
| `test_cutdeck_topic_layout.test_blue_only_on_top_is_studio` | 4 | 9 | `test_top_edge_mostly_not_blue_is_studio`, `test_blue_framed_footage_is_clip` |
| `test_cutdeck_topic_layout.test_dark_set_is_studio` | 2 | 7 | `test_top_edge_mostly_not_blue_is_studio`, `test_blue_framed_footage_is_clip` |
| `test_cutdeck_topic_layout.test_top_edge_mostly_blue_is_clip` | 2 | 14 | `test_blue_framed_footage_is_clip`, `test_classify_routes_by_layout_and_change` |
| `test_cutdeck_topic_layout.test_works_at_other_sizes` | 4 | 14 | `test_blue_framed_footage_is_clip`, `test_classify_routes_by_layout_and_change` |
| `test_cutdeck_topic_speakers.test_a_pause_starts_a_new_turn_even_for_the_same_speaker` | 3 | 8 | `test_speaker_change_is_placed_inside_the_overlap`, `test_turns_follow_the_profile` |
| `test_cutdeck_topic_speakers.test_smoothing_removes_a_single_outlier` | 5 | 2 | `test_turns_follow_the_profile` |
| `test_cutdeck_word_cut.test_a_zero_length_last_word_is_removed_with_its_phrase` | 4 | 30 | `test_touching_words_cut_exactly_at_the_boundary_and_are_flagged_tight`, `test_cut_sits_in_the_pauses_and_keeps_a_natural_pause` |
| `test_cutdeck_word_cut.test_a_zero_length_word_left_behind_by_fitting_does_not_break_the_stretch` | 7 | 37 | `test_overlapping_engine_words_are_still_one_stretch`, `test_review3_zero_length_reordered_word_and_a_touching_jump_back_are_refused_or_ignored` |
| `test_cutdeck_word_cut.test_cut_moves_to_the_quiet_frame_in_the_pause` | 8 | 38 | `test_cut_sits_in_the_pauses_and_keeps_a_natural_pause`, `test_review2_wordless_reach_stops_short_of_the_next_words_onset_and_runs_past_the_last_word` |
| `test_cutdeck_word_cut.test_keep_ranges_never_reaches_past_the_clip_holding_the_edge_word` | 10 | 40 | `test_keep_ranges_keeps_the_phrases_in_place_and_cuts_the_rest`, `test_keep_ranges_cuts_to_the_end_of_the_sequence_not_of_the_track` |
| `test_cutdeck_word_cut.test_keep_ranges_takes_a_span_across_rough_cut_joins_and_places_only_its_outer_edges` | 13 | 46 | `test_keep_ranges_keeps_the_phrases_in_place_and_cuts_the_rest`, `test_keep_ranges_cuts_to_the_end_of_the_sequence_not_of_the_track` |
| `test_cutdeck_word_cut.test_review2_kept_span_rounds_outward_at_double_speed` | 10 | 41 | `test_keep_ranges_keeps_the_phrases_in_place_and_cuts_the_rest`, `test_keep_ranges_cuts_to_the_end_of_the_sequence_not_of_the_track` |
| `test_cutdeck_word_cut.test_review2_zero_length_neighbour_at_a_join_is_not_pulled_into_the_kept_word` | 9 | 41 | `test_keep_ranges_keeps_the_phrases_in_place_and_cuts_the_rest`, `test_keep_ranges_cuts_to_the_end_of_the_sequence_not_of_the_track` |
| `test_cutdeck_word_cut.test_touching_words_cut_at_the_boundary_and_report_its_level` | 5 | 36 | `test_touching_words_cut_exactly_at_the_boundary_and_are_flagged_tight`, `test_a_pause_shorter_than_a_frame_takes_the_boundary_that_intrudes_least` |
| `test_cutdeck_word_cut.test_wordless_sound_is_left_out_by_default` | 4 | 30 | `test_a_piece_takes_along_wordless_sound_that_touches_it`, `test_overlapping_engine_words_are_still_one_stretch` |
| `test_cutdeck_words.test_latin_and_thai_mixed_stay_separate` | 12 | 6 | `test_word_spans_monotonic_non_overlapping_and_bounded`, `test_group_words_into_cues_still_works_after_refactor` |
| `test_cutdeck_words.test_subword_fragments_regroup_at_real_pythainlp_word_boundaries` | 15 | 7 | `test_words_for_job_roundtrips_through_store`, `test_group_words_into_cues_still_works_after_refactor` |
| `test_cutdeck_words.test_words_for_job_returns_empty_when_no_engine_result` | 12 | 21 | `test_source_words_names_a_transcript_in_the_other_language`, `test_source_words_reads_a_store_made_before_chosen_at` |
| `test_cutdeck_words.test_words_for_job_returns_empty_when_raw_words_json_null` | 14 | 21 | `test_source_words_names_a_transcript_in_the_other_language`, `test_source_words_reads_a_store_made_before_chosen_at` |
| `test_hks_audit.test_an_adjustment_layer_blurs_only_the_tracks_below_it` | 6 | 4 | `test_blur_samples_classify_clock_zoom_and_blur` |
| `test_hks_audit.test_picture_is_the_topmost_footage_or_hold_and_overlays_are_skipped` | 13 | 6 | `test_blur_samples_classify_clock_zoom_and_blur`, `test_blur_follows_the_clock_and_skips_a_zoomed_insert` |
| `test_hks_bleep.test_compounds_are_not_swears` | 4 | 5 | `test_a_swear_split_across_pieces_is_found_inside_a_keep_only` |
| `test_hks_breaks.test_shared_span_is_what_most_partners_share` | 9 | 22 | `test_heard_ends_where_the_file_stops_sounding_like_the_clip`, `test_a_clip_matches_where_it_was_put_despite_gain_and_tilt` |
| `test_hks_build.test_compare_allows_exactly_one_frame_and_flags_two` | 7 | 50 | `test_compare_finds_a_shift_past_one_frame_a_level_change_and_lost_motion`, `test_compare_passes_on_identical_input_and_on_a_smoke_build` |
| `test_hks_build.test_compare_lists_missing_and_extra_items` | 6 | 50 | `test_compare_finds_a_shift_past_one_frame_a_level_change_and_lost_motion`, `test_compare_passes_on_identical_input_and_on_a_smoke_build` |
| `test_hks_build.test_pairs_in_sync_audio_with_its_video_and_keeps_the_rest_apart` | 8 | 30 | `test_smoke_takes_the_first_item_of_each_kind`, `test_compare_finds_a_shift_past_one_frame_a_level_change_and_lost_motion` |
| `test_hks_cache.test_a_group_loses_its_small_index_before_its_data` | 12 | 3 | `test_trim_keeps_groups_used_in_the_last_day_even_over_the_limit` |
| `test_hks_cache.test_touch_makes_a_group_recent_again` | 6 | 4 | `test_trim_keeps_groups_used_in_the_last_day_even_over_the_limit` |
| `test_hks_cache.test_trim_drops_the_biggest_groups_whole_until_under_the_limit` | 9 | 3 | `test_trim_keeps_groups_used_in_the_last_day_even_over_the_limit` |
| `test_hks_clock.test_clock_in_frame_on_fixtures` | 8 | 8 | `test_clock_fraction_on_a_built_video`, `test_clock_in_frame_rejects_a_full_frame` |
| `test_hks_corrections.test_a_new_rule_for_a_repeated_correction_names_the_rule_that_cites_it` | 8 | 1 | `test_a_planted_break_turns_its_check_red` |
| `test_hks_corrections.test_intake_names_a_conflicting_rule_and_supersede_resolves_it` | 12 | 37 | `test_no_unjudged_rule_conflict`, `test_a_planted_break_turns_its_check_red` |
| `test_hks_corrections.test_intake_on_an_existing_rule_marks_the_repeat` | 11 | 2 | `test_a_planted_break_turns_its_check_red` |
| `test_hks_corrections.test_intake_writes_the_correction_the_rule_and_the_skills` | 12 | 36 | `test_no_unjudged_rule_conflict`, `test_a_planted_break_turns_its_check_red` |
| `test_hks_covers.test_stories_run_to_the_next_story` | 2 | 5 | `test_candidates_stay_in_the_story_and_rank_the_nearest_first`, `test_no_picture_in_the_story_gives_no_candidate` |
| `test_hks_cut_check.test_a_cover_never_in_sync_is_not_a_hold` | 4 | 15 | `test_a_j_cut_whose_held_picture_shows_someone_talking_is_unsafe`, `test_a_straight_cut_mid_speech_in_plain_view_is_listed_on_both_sides` |
| `test_hks_cut_check.test_a_cut_in_a_gap_between_words_is_a_pause_even_without_quiet_audio` | 6 | 43 | `test_a_straight_cut_mid_speech_in_plain_view_is_listed_on_both_sides`, `test_a_j_cut_whose_held_picture_shows_someone_talking_is_unsafe` |
| `test_hks_cut_check.test_a_j_cut_held_on_a_silent_picture_is_safe` | 5 | 21 | `test_a_j_cut_whose_held_picture_shows_someone_talking_is_unsafe`, `test_a_straight_cut_mid_speech_in_plain_view_is_listed_on_both_sides` |
| `test_hks_cutpoints.test_cache_key_distinguishes_footage_and_invalidates_when_modified` | 14 | 1 | `test_scan_rebuilds_an_entry_whose_data_file_was_trimmed` |
| `test_hks_cutpoints.test_still_runs_allow_a_ticking_clock_but_not_motion` | 10 | 11 | `test_still_runs_split_at_a_hard_cut_and_merge_over_a_flash` |
| `test_hks_day.test_markers_replace_only_the_earlier_draft` | 6 | 4 | `test_markers_go_on_a_named_sequence` |
| `test_hks_enforce.test_a_body_start_past_the_hook_and_sting_fails` | 3 | 5 | `test_a_show_end_that_leaves_a_short_body_fails`, `test_a_failed_control_and_each_unanswered_rule_fail_the_handover` |
| `test_hks_gold.test_a_full_hd_file_at_default_scale_frames_like_a_720p_file_at_150` | 6 | 41 | `test_cut_is_uncovered_only_when_the_main_shot_jumps_on_both_sides`, `test_a_frame_hold_still_over_a_cut_covers_it` |
| `test_hks_gold.test_a_held_frame_of_the_footage_is_a_still_and_covers_its_cut` | 7 | 48 | `test_a_frame_hold_still_over_a_cut_covers_it`, `test_cut_is_uncovered_only_when_the_main_shot_jumps_on_both_sides` |
| `test_hks_gold.test_body_starts_after_the_hook` | 7 | 37 | `test_a_frame_hold_still_over_a_cut_covers_it`, `test_cut_is_uncovered_only_when_the_main_shot_jumps_on_both_sides` |
| `test_hks_gold.test_continuous_source_and_a_muted_censor_are_not_cuts` | 7 | 28 | `test_min_jump_frames_ignores_short_jumps`, `test_a_frame_hold_still_over_a_cut_covers_it` |
| `test_hks_gold.test_jump_across_media_has_no_size_and_slow_motion_tail_is_a_cover` | 8 | 45 | `test_cut_is_uncovered_only_when_the_main_shot_jumps_on_both_sides`, `test_a_frame_hold_still_over_a_cut_covers_it` |
| `test_hks_judge.test_an_answer_keeps_the_lines_its_prompt_showed` | 9 | 34 | `test_an_answer_is_select_only`, `test_the_prompt_holds_the_lines_and_no_times_are_asked_for` |
| `test_hks_layout.test_no_drops_reads_the_picture` | 3 | 4 | `test_drop_seconds_are_bumper_and_runs_merge`, `test_red_wall_is_studio` |
| `test_hks_layout.test_picture_without_the_set_colours_is_footage` | 4 | 11 | `test_red_wall_is_studio`, `test_blue_frame_under_the_ticker_is_clip` |
| `test_hks_layout.test_set_panels_are_studio` | 4 | 15 | `test_blue_frame_under_the_ticker_is_clip`, `test_red_wall_is_studio` |
| `test_hks_piece_ends.test_an_end_in_a_pause_is_not_flagged` | 3 | 22 | `test_every_end_needs_a_verdict`, `test_flags_an_end_in_running_speech_on_a_connective` |
| `test_hks_piece_ends.test_ends_before_the_body_are_left_out` | 2 | 12 | `test_every_end_needs_a_verdict`, `test_finished_on_a_flagged_end_needs_a_reason` |
| `test_hks_rule_conflicts.test_a_negator_flips_the_instruction` | 4 | 18 | `test_only_returns_pairs_with_the_given_rule`, `test_no_unjudged_rule_conflict` |
| `test_hks_rule_conflicts.test_cut_as_a_noun_is_not_an_instruction` | 2 | 7 | `test_no_unjudged_rule_conflict`, `test_a_planted_break_turns_its_check_red` |
| `test_hks_rule_conflicts.test_numbers_in_a_rule_do_not_split_its_clause` | 4 | 18 | `test_only_returns_pairs_with_the_given_rule`, `test_no_unjudged_rule_conflict` |
| `test_hks_rule_conflicts.test_opposite_instructions_on_different_topics_are_not_flagged` | 2 | 5 | `test_no_unjudged_rule_conflict`, `test_only_returns_pairs_with_the_given_rule` |
| `test_hks_rule_conflicts.test_opposite_instructions_on_one_topic_are_flagged` | 3 | 17 | `test_only_returns_pairs_with_the_given_rule`, `test_no_unjudged_rule_conflict` |
| `test_hks_rule_conflicts.test_same_instruction_twice_is_not_flagged` | 2 | 7 | `test_no_unjudged_rule_conflict`, `test_only_returns_pairs_with_the_given_rule` |
| `test_hks_score.test_boundaries_match_start_to_start_and_end_to_end` | 5 | 41 | `test_gold_proposal_flags_only_the_uncovered_cut_as_a_jump`, `test_an_edge_matches_at_most_once` |
| `test_hks_score.test_edge_exactly_half_a_second_away_hits_and_just_over_misses` | 4 | 39 | `test_an_edge_matches_at_most_once`, `test_gold_proposal_flags_only_the_uncovered_cut_as_a_jump` |
| `test_hks_score.test_gold_against_itself_is_perfect` | 5 | 58 | `test_gold_proposal_flags_only_the_uncovered_cut_as_a_jump`, `test_classes_precision_by_proposed_length_recall_over_gold` |
| `test_hks_score.test_keep_all_has_no_drops_so_precisions_are_none_not_zero` | 6 | 46 | `test_file_span_covers_every_footage_file`, `test_gold_proposal_flags_only_the_uncovered_cut_as_a_jump` |
| `test_hks_score.test_seconds_agreement_precision_recall` | 7 | 44 | `test_gold_proposal_flags_only_the_uncovered_cut_as_a_jump`, `test_classes_precision_by_proposed_length_recall_over_gold` |
| `test_hks_score.test_touching_ranges_merge_and_a_sub_frame_gap_is_no_drop` | 5 | 43 | `test_gold_proposal_flags_only_the_uncovered_cut_as_a_jump`, `test_classes_precision_by_proposed_length_recall_over_gold` |
| `test_hks_score.test_two_media_sum_and_keeps_outside_the_span_are_ignored` | 8 | 43 | `test_gold_proposal_flags_only_the_uncovered_cut_as_a_jump`, `test_classes_precision_by_proposed_length_recall_over_gold` |
| `test_hks_turns.test_host_share_counts_only_host_turns` | 2 | 1 | `test_a_detector_that_calls_everything_host_fails_the_check`, `test_the_labels_themselves_pass_and_set_the_story1_ceiling` |
| `test_hks_turns.test_precision_and_recall_skip_the_collar_and_unlabelled_time` | 6 | 8 | `test_the_labels_themselves_pass_and_set_the_story1_ceiling`, `test_a_detector_that_calls_everything_host_fails_the_check` |
| `test_hks_words.test_a_keep_with_no_word_is_a_hole` | 5 | 15 | `test_every_long_keep_with_a_word_passes`, `test_one_long_hole_fails_even_above_the_bar` |
| `test_hks_words.test_a_word_only_touching_the_edge_does_not_count` | 3 | 10 | `test_every_long_keep_with_a_word_passes`, `test_one_long_hole_fails_even_above_the_bar` |
| `test_hks_words.test_bar_is_97_percent` | 7 | 18 | `test_every_long_keep_with_a_word_passes`, `test_one_long_hole_fails_even_above_the_bar` |
| `test_hks_words.test_short_keeps_are_not_counted` | 3 | 6 | `test_every_long_keep_with_a_word_passes`, `test_one_long_hole_fails_even_above_the_bar` |
| `test_hks_words.test_words_of_another_file_do_not_count` | 3 | 5 | `test_every_long_keep_with_a_word_passes`, `test_one_long_hole_fails_even_above_the_bar` |
| `test_prproj_anchor_check.test_an_uncompensated_anchor_move_shows_up_as_drift` | 5 | 20 | `test_compensated_anchor_move_moves_nothing_and_lands_on_the_target`, `test_uniform_off_reads_scale_as_height_and_scale_width_as_width` |
| `test_prproj_anchor_check.test_positive_rotation_is_clockwise_on_screen` | 4 | 16 | `test_compensated_anchor_move_moves_nothing_and_lands_on_the_target`, `test_uniform_off_reads_scale_as_height_and_scale_width_as_width` |
| `test_prproj_donor.test_donor_without_a_param_only_renames` | 5 | 49 | `test_donor_changes_one_scale_the_name_and_the_guid_only`, `test_donor_grafts_an_effect_with_fresh_objects_and_leaves_the_rest` |
| `test_prproj_reader.test_effects_carry_source_text_and_keyframes` | 11 | 53 | `test_keyframe_clip_time_is_time_minus_source_in`, `test_an_unreadable_source_text_is_marked_and_the_rest_still_read` |
| `test_prproj_reader.test_key_parses_scalar_and_point_records` | 4 | 7 | `test_donor_changes_one_scale_the_name_and_the_guid_only`, `test_pixels_match_what_was_typed_into_effect_controls` |
| `test_prproj_reader.test_motion_keyframes_are_clip_relative` | 5 | 59 | `test_pixels_match_what_was_typed_into_effect_controls`, `test_donor_changes_one_scale_the_name_and_the_guid_only` |
| `test_prproj_reader.test_parse_source_text_runs_carry_their_own_font` | 6 | 36 | `test_parse_source_text`, `test_run_colours_can_change_mid_word` |
| `test_prproj_reader.test_reads_uncompressed_xml` | 4 | 16 | `test_a_frame_hold_reports_the_held_source_time`, `test_a_track_lists_its_transitions` |
| `test_prproj_reader.test_real_probe_project_text_layers` | 6 | 82 | `test_keyframe_clip_time_is_time_minus_source_in`, `test_donor_grafts_an_effect_with_fresh_objects_and_leaves_the_rest` |
| `test_prproj_reader.test_repeated_source_text_blob_is_stored_once_by_hash` | 17 | 50 | `test_keyframe_clip_time_is_time_minus_source_in`, `test_an_unreadable_source_text_is_marked_and_the_rest_still_read` |
| `test_prproj_reader.test_run_fill_and_stroke_colour` | 10 | 44 | `test_stroke_is_only_reported_when_switched_on`, `test_italic_and_underline_flags` |
| `test_prproj_reader.test_text_clip_transform_group` | 7 | 56 | `test_donor_changes_one_scale_the_name_and_the_guid_only`, `test_pixels_match_what_was_typed_into_effect_controls` |
