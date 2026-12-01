# Pass 3, transcribe tests: evidence

Goal: cut tracked code toward 46,500 lines. This pass covers every `tests/test_*.py` that does
not start with `test_cutdeck_`, `test_hks` or `test_prproj` (PR #218's two files excluded).

## How the runs were made

- Lever: `tools/debloat/mutants.py`, unmodified, one process per source file, each in its own
  copy of a `git archive` snapshot (`drive` helper, not committed).
- Contexts: `who_tests_what`-style coverage (`dynamic_context = test_function`), filtered to the
  in-scope tests that cover at most 8 source files (577 of 608). Filtering can only hide a
  killer, never invent one. The 31 pipeline-wide tests it leaves out were not deletion
  candidates.
- Timeout-shaped mutants (every covering test "killed" it) were rerun once each, timed, with the
  lever's own mutate code: 294 of 299 finished in under 30 s with the same killers. The 5 that
  timed out or changed block any deletion that leans on them.
- Master moved during the run (#218, #219, #220). `review.py`, `flywheel/diff.py`,
  `review_report.py` and `engines/_batch.py` changed or went, so tests covering them stayed.
  `db/store.py` lost three functions; their mutants are dropped and tests covering them stayed.
  Kills by the deleted `test_flywheel_diff_span` and `test_passage_review` were dropped.
- Keep-list, whatever the matrix says: reconciler, engine contract, unload/VRAM and "without
  loading", eval gate (gate, regression, unresolved, baseline, bootstrap CI, metrics version,
  eval_run), cue overlap, and all of `test_eval_run_schema_migration`, `test_eval_paired`,
  `test_phase_a_ci`, `test_eval_gate`, `test_eval_baseline_partitioning`,
  `test_engine_unload_order`, `test_engine_base_unload`.
- Param ids in the new tables carry no spaces: the lever's `FAILED` regex dropped spaced ids
  until it was fixed mid-run. No in-scope test has a spaced id, so the fix changes nothing here.

## Commit 1-2: table-drive

| File | Lines | Cases | Pin |
|---|---|---|---|
| `test_thai_atoms.py` | 484 → 344 | 73 → 73 | filtered run, see below |
| `test_faster_whisper_truncation_recovery.py` | 358 → 269 | 25 → 25 | filtered run, see below |
| `test_shorts_check.py` | 138 → 115 | 17 → 17 | 70 killed before, 70 after |

Pin for the first two: contexts filtered to those two modules, before at e6ae80a and after at
the table-drive head, over `split.py`, `atoms.py`, `words.py`, `faster_whisper.py`,
`contracts.py`. The first pass differed on 6 of 507 mutants, each also decided by tests the table-drive did not
touch (the box was at 100% CPU and short of memory). A timed rerun of those 6 on both sides gave
the same answer: killed sets equal at 264. Files: `p3-transcribe/pin_table_drive.json`.

## Commit 3: mutant-redundant deletions

Run A (e6ae80a, 52 files, 2,671 mutants) gave the matrix. A test went only when it killed at
least one mutant, every file it covers was mutated, and every mutant it killed is still killed
by a kept test (greedy, largest test first). 204 test functions and 11 table rows went.

`p3-transcribe/deleted.md` lists each deleted test with the mutants it killed and a kept test
that kills each.

Verification run V at the deletion head, over the 35 files where a deleted test killed a mutant,
contexts recaptured at that head and filtered to tests that killed something in run A:
1,348 mutants killed in run A on those files, 1,396 in run V. One was lost:
`subtitles/__init__.py::_ms_to_srt#2`, killed in A only by a kept test; a timed rerun on both
heads kills it on neither, so A's kill was load noise. The 49 gained were scored "broke
collection" (34) or survived (15) in run A on the loaded box. No mutant a deleted test killed
went unkilled: all 686 are killed at the head.

`p3-transcribe/kill_matrix.json` holds both matrices and the killed sets.
