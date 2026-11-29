# Pass 3, CutDeck node tests, group 1: evidence

Goal: cut tracked code toward 46,500 lines. This group cuts its node tests by table-driving
repeated cases and deleting cases whose mutants another case in the same file kills
(`docs/debloat/RECIPE.md`, Pass 3).

## Files

- `kills-before.json`: per test file, every mutant `tools/debloat/mutants_js.py` made at
  e6ae80a (coverage `output/debloat/after_p1/v8/`), killed ones with the cases that killed them.
- `kills-after.json`: the same run at this branch's head, with coverage recaptured at the head
  (`output/debloat/p3_g1/v8/`).
- `deleted.json`: every deleted case, each mutant it killed, and one kept case in the same
  file that also kills that mutant.

Mutant ids are `file:line:token:function#n`. `mutants_js.py` gives two sites of one token on
one line the same id, so `#n` numbers them in run order.

## How the cuts were chosen

One `mutants_js.py` run per test file, no `--cap`. For each file, a weighted set cover over its
kill matrix (cost = the case's lines) keeps the cheapest set of cases that still kills every
killed mutant. Every other case that killed something went. Cases that killed nothing stayed.
A failure with no case named (`file::*`, or node's own `not ok - tests\file.cjs` line, a crash or
timeout) never counted as cover. Helpers and fixture branches inside a test file that only the
deleted cases used went with them.

## Results

| test file | mutants before | killed before | mutants after | killed after | killed set equal | cases deleted |
|---|---|---|---|---|---|---|
| `cutdeck_adj_matte_hold.test.cjs` | 740 | 263 | 740 | 263 | yes | 4 |
| `cutdeck_al_autocreate.test.cjs` | 111 | 60 | 111 | 60 | yes | 2 |
| `cutdeck_al_create_probe.test.cjs` | 102 | 56 | 102 | 56 | yes | 1 |
| `cutdeck_al_placement.test.cjs` | 46 | 37 | 46 | 37 | yes | 6 |
| `cutdeck_al_project.test.cjs` | 50 | 40 | 50 | 40 | yes | 3 |
| `cutdeck_al_track_pick.test.cjs` | 68 | 38 | 68 | 38 | yes | 6 |
| `cutdeck_align_panel.test.cjs` | 599 | 153 | 599 | 153 | yes | 9 |
| `cutdeck_align_poll_rate.test.cjs` | 184 | 32 | 184 | 32 | yes | 2 |
| `cutdeck_assembly.test.cjs` | 83 | 54 | 80 | 54 | yes | 10 |
| `cutdeck_build_sequence.test.cjs` | 265 | 115 | 265 | 115 | yes | 9 |
| `cutdeck_component_access.test.cjs` | 95 | 67 | 95 | 67 | yes | 12 |
| `cutdeck_control.test.cjs` | 208 | 115 | 208 | 115 | yes | 10 |
| `cutdeck_controller.test.cjs` | 13 | 12 | 13 | 12 | yes | 6 |
| `cutdeck_cut_plan_apply.test.cjs` | 60 | 40 | 60 | 40 | yes | 4 |
| `cutdeck_effects_keyframes.test.cjs` | 84 | 43 | 84 | 43 | yes | 2 |
| `cutdeck_export_frame.test.cjs` | 56 | 28 | 56 | 28 | yes | 1 |
| `cutdeck_feature_adjust.test.cjs` | 59 | 19 | 59 | 19 | yes | 1 |
| `cutdeck_feature_hks.test.cjs` | 121 | 46 | 121 | 46 | yes | 5 |
| `cutdeck_feature_presets.test.cjs` | 23 | 11 | 23 | 11 | yes | 1 |
| `cutdeck_feature_probes.test.cjs` | 246 | 23 | 246 | 23 | yes | 1 |
| `cutdeck_feature_rough_cut.test.cjs` | 40 | 19 | 40 | 19 | yes | 7 |
| `cutdeck_feature_sync.test.cjs` | 15 | 6 | 15 | 6 | yes | 1 |
| `cutdeck_feature_transcript.test.cjs` | 26 | 13 | 26 | 13 | yes | 2 |
| `cutdeck_frame_bounds.test.cjs` | 65 | 38 | 65 | 38 | yes | 2 |
| `cutdeck_frame_bounds_edges.test.cjs` | 65 | 42 | 65 | 42 | yes | 4 |
| `cutdeck_gate_issue54.test.cjs` | 162 | 17 | 100 | 17 | yes | 4 |

Where the mutant count drops (`assembly`, `gate_issue54`), the deleted cases were the only
callers of a function (`identifyRate`; `features/align.js`, whose require went with its case).
Every mutant lost that way had survived before.

Table-drive commit (3f9b0cb): `al_create_probe` 102 mutants, 56 killed before and after;
`frame_bounds_edges` 65 mutants, 42 killed before and after. Case names and counts unchanged.

## Reruns

- `frame_bounds_edges` baseline: the first run at e6ae80a counted one extra kill
  (`frameBounds.js:48:===:hasOtherClips`), made only by a file-level `*` failure. A second run of
  the unchanged file at e6ae80a did not repeat it; that second run is the baseline here.
- `controller` baseline: the first run failed its null control under load (the timing cases
  flake when the machine is busy). It was rerun alone.
- `align_panel`, `adj_matte_hold`, `frame_bounds_edges` and `frame_bounds` after-runs: the
  machine ran out of page file mid-run (`WinError 1455`). Each was rerun; the `frame_bounds`
  rerun also dropped a crash-only `*` kill that the out-of-memory run had added.
- Named-case check: in the after-runs two mutants were killed only by a file-level failure where
  the baseline named cases (`host/ticks.js:23:!==:toTicks` in `adj_matte_hold`,
  `timeline/adjustmentLayer.js:175:!==:pickPlacementTracks` in `al_track_pick`). Applied one at a
  time at head, each still fails named kept cases (8 in `adj_matte_hold`; "footage appearing on
  the chosen track before placing aborts" in `al_track_pick`). Every other mutant a deleted case
  killed is killed by a named kept case in `kills-after.json`.

## Not done

`cutdeck_driver.test.cjs` (27 cases): one run of the file takes 30 s, so its 240 sites cost about
2 h per mutation run. It is untouched. `adobe_api` and `fake_premiere` cover no `uxp/cutdeck`
function, so nothing in them can be proven redundant. `feature_align` had no redundant case.
