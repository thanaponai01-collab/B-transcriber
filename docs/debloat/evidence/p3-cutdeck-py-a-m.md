# Pass 3, Python a-m: kill matrices and deleted tests

Scope: `tests/test_cutdeck_[a-m]*.py`, base e6ae80a. Lever: `tools/debloat/mutants.py`, one source file
per run, in scratch worktrees. The matrices themselves are in
[p3-cutdeck-py-a-m-kills.json](p3-cutdeck-py-a-m-kills.json).

## How the runs were made

- **Coverage.** Before: `output/debloat/after_p1/py_contexts.json` (e6ae80a). After: the Python half
  of `who_tests_what.sh` (same `.coveragerc`) over the test files whose tests cover the mutated
  source, so each mutated file's record is complete: live_check (its own tests), keys
  (keys, helper_v2, command_log), pieces and core (driver_commands, hks_reels), frame_bounds and
  mogrt_text (their own tests).
- **Guard.** A pytest plugin loaded with `PYTEST_ADDOPTS="-p mutguard"` stopped a mutant from
  reaching the shared Premiere or the live helper. It refuses connections to ports 7880-7899
  (socket and asyncio), replaces `screenshot.premiere_window`, `win_input._send`/`_bring_to_front`,
  `keys._send`/`_bring_to_front`, `menu._bring_to_front` and `premiere_ui._user32` with a raise, and
  refuses a `cutdeck.helper` process on those ports. Tests that patch one of these still win. With
  the guard the 178 tests in scope pass, and each run's null control (every covering test on
  unmutated code) passed. `PYTHONDONTWRITEBYTECODE=1`.
- **Rule.** A test went only when it covers no file outside the mutated set, killed at least one
  mutant, and every mutant it killed is killed by a kept test in this scope. Tests in other
  files did not count, because other workers delete there at the same time.
- **Flaky runs replaced.** The first before-runs of pieces and mogrt_text, and one after-run of
  frame_bounds, ran while the machine was short of memory (`WinError 8` when spawning). Mutants
  broke collection there, and some kills were not recorded. Pieces and mogrt_text were rerun at
  e6ae80a. The clean runs give the same set of tests to delete. Frame_bounds was rerun after the
  deletion. The table below uses the clean runs only.

## Killed sets, before and after

| Source | Mutants | Killed before | After table-driving | After deleting |
| --- | --- | --- | --- | --- |
| cutdeck/commands/pieces.py | 195 | 157 | not run (no table) | 157, same set |
| cutdeck/commands/core.py | 6 | 5 | not run (no table) | 5, same set |
| cutdeck/live_check.py | 24 | 23 | 23, same set | 23, same set |
| cutdeck/frame_bounds.py | 36 | 23 | not run (no table) | 23, same set |
| cutdeck/keys.py | 82 | 47 | not run (no table) | 47, same set |
| cutdeck/menu.py | 9 | 9 | not run (no table) | no deletion covers it |
| cutdeck/mogrt_text.py | 107 | 87 | not run (no table) | 87, same set |

Collected cases (`pytest --collect-only -q`): live_check 8 -> 8 after table-driving. After the
deletions: driver_commands 40 -> 32, frame_bounds 13 -> 8, keys 9 -> 8, live_check 8 -> 6,
mogrt_text 18 -> 16. The other nine files have the same counts.

## Table-driven

- `test_cutdeck_live_check.py`: helper down, panel closed, older panel and unreadable sequence
  become `test_a_missing_piece_stops_the_check_and_says_why`, with 4 cases that keep their inputs
  and expected steps. The two cases that had not checked `selection is None` now check it, which
  is also what the code returns for them.

## Deleted, with the mutants a kept test kills for them

The count is the number of mutants the test killed. Each one is killed by at least one kept
in-scope test. The `deleted` key of the JSON lists every one.

| Test | Lines | Mutants |
| --- | --- | --- |
| driver_commands `test_paste_pieces_costs_the_same_whatever_the_piece_count` | 11 | 91 |
| driver_commands `test_paste_pieces_without_a_template_pastes_into_the_existing_target_in_place` | 14 | 90 |
| driver_commands `test_paste_from_puts_every_track_of_the_range_at_the_place_and_cleans_up` | 11 | 37 |
| driver_commands `test_paste_from_keeps_a_gap_at_the_start_of_the_range` | 7 | 35 |
| driver_commands `test_a_failed_paste_does_not_count_toward_the_per_piece_guard` | 9 | 32 |
| driver_commands `test_arrange_clones_a_long_reorder_in_batches_from_fresh_reads` | 8 | 28 |
| driver_commands `test_arrange_is_four_steps_whatever_the_block_count` | 8 | 28 |
| driver_commands `test_paste_pieces_refuses_a_missing_template_before_any_cut` | 10 | 16 |
| frame_bounds `test_box_is_found_over_an_opaque_background_too` | 3 | 18 |
| frame_bounds `test_box_is_only_the_clip_that_was_switched_off` | 3 | 18 |
| frame_bounds `test_invisible_colour_in_transparent_pixels_is_ignored` | 6 | 18 |
| frame_bounds `test_single_frame_drawn_bounds` | 6 | 17 |
| frame_bounds `test_identical_frames_give_no_box` | 3 | 5 |
| live_check `test_a_selection_is_flagged_as_editable` | 5 | 5 |
| live_check `test_premiere_not_running_stops_at_the_first_step` | 5 | 2 |
| mogrt_text `test_bake_by_index_counts_text_controls_only` | 3 | 16 |
| mogrt_text `test_bake_refuses_styles_a_template_cannot_take` | 5 | 13 |
| keys `test_a_blocked_command_touches_nothing` | 6 | 1 |

The keys test is not in the JSON's `deleted` key. Its one mutant, `cutdeck/keys.py:103:BoolOp:27`
(`path or active_kys()` turned into `and`), is killed by every test that covers `load`. My
analysis flags that pattern because a 300 s timeout also looks like that. I checked this one by
reading the code: `ET.parse(None)` raises at once, so it is not a hang. The kept
`test_blocked_unbound_and_unknown_keys_are_refused` and
`test_presses_only_when_the_timeline_kept_the_sequence` kill it.

## Not run, and why

The machine ran at 99% CPU with other workers, so one mutant cost 10 to 30 s. These files were
not mutated, so every test that covers them stays:

- `driver_commands.py` (463 sites): the `prepare` checks in test_cutdeck_driver_commands.py.
- `helper.py`, `ai_backend.py`, `sync_plan.py`, `premiere_cli.py`, `mcp_server.py`: helper_v2,
  mcp_backend, command_log, helper, helper_cleanup, helper_restart, live_premiere and most of
  cdv_startup.
- `sequence_model.py`, `timebase.py`, `sync.py`, `audio_extract.py`: audio_extract.
- `prproj_reader.py`, `text_document.py`: the mogrt_text tests that bake Premiere templates.

`helper_protocol.py` was mutated once (40 mutants, 12 broke collection under memory pressure).
The only test it could free is `test_client_joins_a_fragmented_reply`, 2 lines, so it was kept.

## Lever issue found

`mutants.py` reads failures with `^FAILED (\S+?)(?: - |$)`. A parametrized case whose id has a
space, such as `[change0-unknown style]`, never matches, so its kills are not recorded. Missing
kills only keep more tests, so a deletion is never unsafe because of it. But a table must use
`ids=` without spaces, or its before and after sets differ (the first live_check table lost 5
kills this way). Tests that already have such ids include `test_bake_refuses_a_bad_style` and
`test_bake_rewrites_premiere_source_text_keeping_its_style`.
