# Debloat recipe

Goal: cut tracked code (product + tests, `reference/` excluded, counted by
`python tools/debloat/count.py`) from 96,737 lines toward 46,500 in three passes. The owner chose
evidence-only cuts plus four retired areas (2026-11-29): research tools and gate scripts, the
flywheel and web editor, the unbuilt engines, and SubtitleDesk. Live features that agents ran in
the last 30 days stay. The final number is reported against 46,500, gap included.

Every deletion PR follows this file. A worker does not edit it.

## Evidence

- `tools/debloat/usage.py`: 30 days of Claude Code transcripts and every helper command log.
  Shows what agents ran (python -m modules, scripts, premiere_cli and helper commands).
- `tools/debloat/reach.py usage.json`: product files that no entry (`features/*.md`), launcher,
  hook, skill script or 30-day run reaches through imports.
- `tools/debloat/who_tests_what.sh`: per-test Python coverage and per-file V8 coverage, captured
  at the baseline head in `output/debloat/baseline/` (main checkout).
- `tools/debloat/golden.py`: per-clip harness metrics, captured twice at the baseline in
  `output/debloat/golden_base_1.json` and `_2.json` (main checkout).

## Pass 1: cut product code

1. Delete the files and symbols in the PR's scope. Nothing outside it.
2. Search every removed module path, file name and public symbol across the whole repo,
   Markdown, YAML, JSON, `.cmd` and `.vbs` included (`rg -n`). Remove each import, registry
   entry, config key, launcher line and doc row that names it. Docs say what exists now; drop
   the row, don't write "removed".
3. A test that can no longer import is deleted in the same PR: the whole file if it only tests
   removed code, otherwise only its cases for removed code. List each in the PR body under
   "Forced test deletions". Every other test stays for pass 2.
4. Keep `transcribe/db/schema.sql` tables and columns. The user's database holds that data.
   Drop only store functions nothing calls any more.
5. Never touch `reference/`, `tools/debloat/`, `docs/PREMIERE_FACTS.md` live rows of kept
   commands, or code outside the scope that "looks unused". Report it instead.

## Pass 2: tests whose covered code is gone

A test goes when every product line it covered at the baseline (`output/debloat/baseline/`)
is deleted, or it asserts only on removed behavior. A test that also covers kept code stays.

## Pass 3: reduce the remaining tests

Two kinds of change, in this order, each its own commit:

1. **Table-drive** cases that repeat one shape (`pytest.mark.parametrize`, a `for` over cases
   calling `test(...)` in node:test). Every case keeps its inputs and its expected value. Pin:
   the collected case count (`pytest --collect-only -q`, node's `ℹ tests`) is unchanged, and
   the mutation run over the touched files kills the same mutant set before and after.
2. **Delete mutant-redundant tests.** Run `tools/debloat/mutants.py` (Python) or
   `tools/debloat/mutants_js.py` (node) over the source files the group's tests cover, in
   your own worktree, using coverage captured at your head (`who_tests_what.sh`). A test may
   go only when:
   - it killed at least one mutant (a test in `kill_nothing` stays: these operators don't
     reach strings, error types or order);
   - every function it covers was mutated in that run (no `--cap`);
   - every mutant it killed is killed by a test that stays. After deleting, rerun the run
     and show its killed set unchanged.
   Shared fakes and fixtures (`tests/fakes/`, `tests/fixtures/`) stay unless no remaining test
   uses a piece of them.

A deleted test is listed in the PR with the mutant ids that another test covers for it, in a
linked evidence file, not the body.

## Checks every PR runs (report each with its numbers)

- `python tools/debloat/count.py` before and after.
- `python -m pytest -q -p no:cacheprovider tests`: 0 failed. Baseline 1815 passed, 34 skipped.
- `node --test tests/*.cjs`: 0 failed (includes the Adobe API check and route proof). Baseline
  849 passed.
- A change under `transcribe/` or to `transcribe/config.yaml`: `python tools/debloat/golden.py
  --main E:/Me/5.Claude/Transcriber_v2 <out>.json` equals `golden_base_1.json` clip for clip.
  Only one harness runs on the GPU at a time.
- A change under `cutdeck/` or `uxp/cutdeck/`: list what verify-cutdeck must drive. The lead
  batches the live runs on the shared Premiere.

## PR

Branch from `master` in your own worktree. Title `refactor(scope): subject`. Body under 40
lines: Why (open with the goal line), What changed, Scope, Forced test deletions, Blast Radius,
Verification (the checks above with numbers). Open it ready for review, not draft. Don't merge.
