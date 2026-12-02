# Command layer: cheaper to grow and to use, behaviour held equal

Goal: make CutDeck's command layer (`cutdeck/driver_commands.py`, `cutdeck/commands/`, `pp.py`,
`Jobs.premiere`, `uxp/cutdeck/features/driver.js`) cheaper to grow and cheaper to use, with
behaviour held equal. Baseline head `495df8bf`. Owner decisions (2026-12-02): error wording stays
exact; commands with no call stay (too new to judge); descriptions stay in Python; desired state is
decided after the evidence below.

## 1. Oracle

`tools/command_oracle.py` gives one input to the baseline table and a candidate at the same moment,
each in its own process, through the helper's own entry (`Jobs.premiere`), with the panel and every
helper `run` replaced by an echo. A difference is any change in accepted or refused, the prepared
arguments (JSON text, so `1`, `1.0` and `True` differ), the exception type or its message, or the
table dump (entries, timeout, routes, jobs flag, panel or helper, order). A baked `.mogrt` compares by
its members, its fresh capsule id removed. Both processes run with `PYTHONHASHSEED=0`: the helper's
"takes no X; it takes: ..." message lists a set, so its order changed between processes before.

Inputs, deduplicated (`tools/command_oracle_inputs.py`):

| Source | Inputs |
|---|---|
| main helper log (`premiere_commands.jsonl`, `.1`, 2026-11-29..12-02) | 31,651 calls |
| five worktree helper logs | 19,913 calls |
| every call the pytest suite makes (captured with `sys.monitoring`, no test edited) | 1,091 calls |
| one seed per command, mutated at every depth, list and string lengths at each limit, boundary numbers, four synthetic jobs | 54,483 |
| distinct after deduplication | 62,521 |

Every one of the 64 commands has inputs it accepts and inputs it refuses. `apply_cuts` needs the
jobs fixture the generator writes (`--jobs <files_dir>/jobs`); without it no input is accepted.

Self-test (`tools/command_oracle_selftest.py`): mutants of the argument checks, in a copy of the
baseline, each fed every input of the commands that reach it. Pass line fixed before each run: at
least 95% flagged, and every miss read by hand.

| Run | Sample | Flagged | Misses read |
|---|---|---|---|
| 1 | seed 0, 150 | 146 | 500/501-item lists and build_sequence `restyle`: no input reached them |
| 2 | seed 0, 150, after inputs added for run 1 | 147 | multicam_cut 500→501 changed only the message (wording was not yet a difference); restyle needed a key two levels deep |
| 3 | seed 0, 150, after inputs added for run 2 | 148 | camera 17; a key three levels deep |
| 4 | seed 7, 150, held out | 145 | 2 equivalent (a bool default that is only type-checked); 200/201-char names; positions past -1..2 |
| 5 | seed 23, 150, held out | 148 | 1 equivalent (`keep_ms` of an internal call, never returned); apply_cuts saw one job only |

Each real miss was closed by an input class, then rechecked on its lines with `--line` (8/8, 17/17,
4/4). Runs 1 and 3 reused the sample the inputs were tuned on; runs 4 and 5 are the honest
figures. The self-test mutates argument checks only: the 15 commands that also rewrite their
arguments are covered by the inputs, not by a mutant.

Not compared: helper `run` bodies (echoed; the word commands are checked by a separate differential
and live), panel JavaScript, whether prepare changes the caller's dict, and dict key order.

## 2. Classification

The 54 distinct prepare functions (56 `*_arguments` with `_range_arguments` and `_focus_arguments`):

| Kind | Count | Commands |
|---|---|---|
| shape only | 24 | read/list/open, markers, probes, playhead, select, effects, params, export_frame, text, menus, keys, hks, dialog |
| cross-field | 18 | build_sequence, cut_copy, duplicate, set_in_out, subsequence, edit_clips, transitions, subclip, read_timeline, the pieces and word commands, multicam_cut, paste_attributes |
| reads the disk | 10 | create_sequence, export_sequence, place_media, import_files, import_sequences, create_project, rough_cut (preset file), create_multicam, srt_subtitles, compile_sequence |
| side effect | 1 | place_text (bakes a .mogrt) |
| reads jobs | 1 | apply_cuts |
| also rewrites what the caller sent | 15 | seconds to ticks, `float()`, `.strip()`, `options` merge, default alignment, `source` dropped from `clips` |

17 of 64 commands check their fields in another order than their params tuple lists them, so a
declaration that sets the check order from the params changes which message a doubly bad input gets.

Calls over the longest window (transcripts since 2026-09-18, every helper log): no call and no caller in
tracked code for make_subclip (+add_subclip), create_multicam (+finish_multicam), multicam_cut,
paste_attributes, remove_piece. All were added 2026-11-26..30. Kept (owner).

Composite duplication: cut_words, clean_speech and keep_words shared 12 to 14 lines each (read the
source, refuse the same name, build the transcript, refuse untranscribed sources, cut a copy, read it
back, new cuts in sound); plan_pieces shared 2.

## 3. Prototypes

| Choice | Pass line (fixed before) | Observed | Verdict |
|---|---|---|---|
| a. JSON Schema per command | 0 oracle differences | 79 differences, 1,221 messages changed on 5 commands; disk, jobs, files and cross-field checks stay code; import +67 ms (jsonschema) | not built |
| a. typed params (parse, don't validate) | 0 oracle differences | 5 differences (null versus absent: `mode=None`, `styles=[]`, `a=None`), 47 messages changed (check order); more lines than today on 4 of 5 | not built |
| a. today's checks, shared helpers | 0 oracle differences | 0 differences; import time unchanged (276 vs 282 ms, noise) | built |
| b. output schemas | logged and fake results accepted; finds a fake/real gap | PASS: 18/18 logged, 20/20 fake; 9 shape gaps in `tests/fakes/premiere.cjs` (muted null, no `reversed`/`adjustment_layer`, unset In/Out as "0", point as `{x, y}`); 12 to 51 lines per command | not built (adds lines); gaps reported |
| c. batch request | removes 10% of command wait per goal | 1.4% median per goal; 2.7 ms per command saved in-process; one caller can no longer interleave, helper-run commands still can | not built |
| d. idempotency key | repeat applies once, under 40 lines, an unintended double write in the logs | mechanism works (40 lines, +43.5 ms per keyed write); no unintended double write in the logs | not built |
| e. spec hash at register | refuses skew, under 30 lines, a skew the name check missed | mechanism works; both real skews were caught by the name check, silently | not built; the silent refusal is the gap |
| f. desired state | design only | compile_sequence cannot edit in place, and 30 of 32 build_sequence calls are in place; transition and effect traffic is a coverage harness | no group justifies merging |

Import time of the table is feature modules, not the declaration style: asyncio 109 ms,
multicam -> premiere_ui -> numpy 98 ms, keys 33 ms, prproj_compile 30 ms; the table's own code 2 ms.
