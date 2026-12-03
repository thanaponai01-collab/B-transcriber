---
name: verify-cutdeck
description: Drive the real CutDeck stack in live Adobe Premiere Pro (helper on ws://127.0.0.1:7891, UXP panel, the menu/keys/screenshot routes) to prove a Premiere command or panel feature works, with recorded evidence. Use after changing anything under cutdeck/ or uxp/cutdeck/, or when asked to show that a Premiere command or panel feature works for real, not just in tests.
---

# Verify CutDeck in live Premiere

CutDeck lets agents and scripts control Premiere. Every Premiere command is one entry in the
table `cutdeck/driver_commands.py`; a command family's code lives in `cutdeck/commands/`
(`pieces.py`: paste_from, paste_pieces, arrange; `hks.py`: hks_handover, hks_status). It runs through the helper
(`python -m cutdeck.helper`, port 7891); panel commands go on to the CutDeck UXP panel inside Premiere, and the menu, key, screenshot and
AI Assistant commands run in the helper itself. Tests use a fake Premiere
(`tests/fakes/premiere.cjs`); this skill drives the real one.

Everything goes through one script:

```
python .claude/skills/verify-cutdeck/scripts/cdv.py <step>
```

Set `PYTHONIOENCODING=utf-8` first (Thai sequence names break the Windows console otherwise).
Run from the repo root. Every step exits 0 on PASS and prints `FAIL <why>` otherwise.

Not covered here: the GPU transcription pipeline. `VERIFY.md` maps features to their automated tests; this
skill is the live check on top.

## Hard rules

- **A run belongs to the session that started it.** `start` records the session; `doctor` and a
  refused `start` name the owner. Never `cleanup` or `start --force` a run another session started:
  wait, or ask the user. Run state is per checkout (`output/verify-cutdeck/current.json`), so two
  sessions in one worktree share it: use your own worktree. A subagent shares its parent's session
  id, so `doctor` calls the parent's open run "this session": a subagent never `cleanup`s a run it
  did not `start` itself. It reports the open run and stops, unless its kickoff says the parent is done
  with that run; then `cleanup --keep-helper` once and `start` its own.
- **The user's go to open the fixture covers the session that asked and the subagents it starts**
  for that task. A session that never asked has no go.
- **One Premiere, one panel, one helper.** The panel connects only to port 7891, so two
  verifications cannot run side by side. Never run two at once. Helper-only commands
  (`screenshot`, `list_menu`, `list_key_commands`) can be tried on a second helper
  (`python -m cutdeck.helper --port 7899 --jobs-dir <scratch dir>`), which has no panel.
- **The user's project is open and is real work.** Edit only the scratch sequence
  `CutDeck verify (scratch)`. Read anything; write nothing else. Undo your own edits.
- **Never export** (`export_sequence`) and never open, close or quit projects: the user does those.
- Never save the project except as the first half of `launch --reload-panel`.
- Some commands save the open project themselves: `cut_copy` and the commands built on it
  (`cut_words`, `clean_speech`, `keep_words`; `uxp/cutdeck/timeline/nativeCut.js`), `make_subclip`,
  `compile_sequence`, `paste_pieces`, `hks_handover`, the multicam commands (`cutdeck/multicam.py`), and
  `build_sequence` with `save`. Run them only in a fixture copy or a copied project, never in the user's
  open project: on 2026-12-01 a `cut_words` check wrote scratch work into a user's fresh task project.
- Kill only what you started (cleanup does this by pid). Never kill Premiere or python by name.

## Launch

Premiere must already be running with a project open. An agent cannot do that step: if
`doctor` fails "Premiere Pro is running", ask the user.

```
cdv.py launch                     # start a helper if none answers; wait for the panel
cdv.py launch --restart-helper    # after changing cutdeck/**/*.py: helper restarts in place on this code
cdv.py launch --reload-panel      # after changing uxp/cutdeck/*: save project, reload panel, wait
```

Ready means `launch` printed `PASS panel connected, N panel commands` (N is what the panel
registered; doctor's "panel offers every command the helper knows" line is the check that matters;
N can exceed that count by panel-internal handlers) and `doctor` exits 0, or exits 1 only on the
"helper is older than the cutdeck code" line when that helper serves another session (see Replay).
When the helper serves only you (no other caller in its command log), run `launch --restart-helper`
and check again.
A WARN "UXP Developer Tool does not point at this checkout" means a panel reload would not load this
checkout's panel code; it blocks nothing unless you changed `uxp/cutdeck/`. The panel reconnects on its own within 5 to 30 s
after a helper restart. If it never connects, the panel is closed: ask the user to open
Window > UXP Plugins > CutDeck (or load it in UXP Developer Tool).

## Doctor

```
cdv.py doctor
```

Read-only. Checks, in order: Premiere running, helper answering, panel connected as the driver,
panel offering every panel command (else it runs older code: `launch --reload-panel`), a
sequence readable, the current selection (a non-empty selection is what `inspect_selection`
reads), the helper started after the newest `cutdeck/**/*.py` change (else
`launch --restart-helper`), that UXP Developer Tool loads this checkout's `uxp/cutdeck`, and
that Premiere's build and command-table hash on disk equal the coverage ledger's. On a mismatch
it lists the LIVE commands to re-probe before anyone trusts a replay.
Run it first, and again whenever anything looks off.

## Drive

```
cdv.py start --label <what>       # new run: evidence folder; remembers the user's active sequence
cdv.py scratch                    # reset "CutDeck verify (scratch)" (9:16, 30 fps): clear it,
                                  #   place a 6 s test clip (V1@0, A1@0), open it
cdv.py call <command> '<json>' [--label x]   # run one command, record request + result
cdv.py shot <label> [--frame]     # Premiere window PNG; --frame adds the scratch frame PNG
cdv.py cleanup [--keep-helper]    # give Premiere back (see Cleanup)
```

`call` takes any command name from `cutdeck/driver_commands.py` with its arguments as JSON.
It sends the helper the same `premiere` request `pp.py` and `Backend().premiere` send, through the standard-library client in
`cutdeck/helper_protocol.py` (tests hold its replies and errors equal to `Backend`'s). Handles to use:

- Sequences by name: `"sequence": "CutDeck verify (scratch)"`.
- Clips by id `V<track>@<start_ticks>` exactly as `read_timeline` prints them. After `scratch`:
  `V1@0` and `A1@0`, 1524096000000 ticks long (6 s; 254016000000 ticks per second; one frame
  at 30 fps is 8467200000).
- Menu items by path, e.g. `"Edit > Undo"`, from `list_menu`. Shortcuts by command name, e.g.
  `cmd.transport.sequence.end`, from `list_key_commands`.
- Undo your edit with `call menu_command '{"path": "Edit > Undo", "focus": null}'`. The key works too
  (since 2026-11-30), but the menu needs no focus and can't land in the wrong panel.

Per-feature recipes: [features/README.md](features/README.md).

## Replay

The coverage ledger (`docs/research/premiere-coverage-ledger.json`, built by
`tools/premiere/catalogue.py` then `tools/premiere/ledger.py`) has one row per Premiere internal
command. A command is LIVE-MODELLED when a golden diff for it sits in
`docs/research/premiere-goldens/`. Two tiers, one step:

```
cdv.py replay                     # offline, every pair, and every menu-route, dialog and Effect Controls case on the helper-side fakes (tests/fakes/premiere_input.py, premiere_dialogs.py, premiere_effect_controls.py); needs no run and no Premiere
cdv.py start --label replay       # before anything live: your own run (replay --live and cleanup act on it)
cdv.py fixture-copy               # copy the fixture master, open it, then close every other fixture copy
cdv.py close-fixture-copies       # close open fixture copies but the active one (refuses if any other project is open)
cdv.py replay --live [--family F | --all]   # offline on that family's pairs only, stop on failure, then live on the open copy
cdv.py replay --live --record     # write the goldens (the starting line) instead of comparing
cdv.py cleanup --keep-helper      # end your run (--keep-helper when the helper was already running before you)
```

- Cases marked `input: true` (the Premiere UI route, e.g. `set_transition_setting`) run only while
  the user has given no input for 5 min; the agent's own clicks and keys do not count
  (`cutdeck.win_input.user_idle_s`). Otherwise the replay reports SKIPPED-INPUT.
- Keep one fixture copy open: every copy holds `fixture simple`, and Window > Timelines picks any
  open project's sequence of that name (PREMIERE_FACTS). `fixture-copy` closes the others itself.
- One fixture copy stays open after `cleanup` (no agent route closes a project the user might own; the
  next `fixture-copy` closes it). Tell the user its name.
- `fixture-copy` opens a project in Premiere. That is the one exception to "never open projects",
  and only with the user's go for this session: ask the user before the first one (the script itself
  asks nothing). Copies stay open (no route closes a project); tell the user which to close.
- Families are the `family` values in `docs/research/premiere-replay-set.json` (`replay --live
  --family nope` lists them).
- The helper may run another checkout's code (the live helper serves every session). A doctor FAIL
  "helper is older than the cutdeck code" matters to the replay only if your change touches code the
  helper runs (`cutdeck/` commands); the replay's snapshot and diff code runs in `cdv.py` itself.
  Never restart a helper another session uses: report the FAIL instead.
- An offline CHANGED right after a change to `cutdeck/prproj_reader.py`, `cutdeck/save_diff.py` or
  `tools/premiere/snapshot.py` means the goldens were read with the old code: if the new reading is
  right, re-record (`replay --live --record` on a fresh copy); if not, the change broke the reader.
  Don't change those files while a replay runs.

- Offline checks that the ledger and the `features/ledger-*.md` files equal a fresh build, every golden
  names a ledger command and a CutDeck command, every kept pair of saves (`before`, `after`,
  `undo`, hashes in the golden) turns back into its golden diff, and the Premiere build on disk is
  the ledger's. It prints how many pairs and commands it checked. **Zero pairs is FAIL, not a pass.**
- Live runs each case in `docs/research/premiere-replay-set.json`. For each case it does setup, then a
  snapshot (`tools/premiere/snapshot.py`: `read_timeline` with params, `list_project`, a save of
  the fixture copy read by `prproj_reader`, and frames), then the drive call, a snapshot, `Edit > Undo`
  and a snapshot. It reports PASS, CHANGED (with the diff of diffs), DID-NOTHING or ERROR (a setup or drive
  call failed: the replay undoes what that case changed and goes on; the run then FAILs), with the drive call's own time (about 0.01-0.04 s for UXP and menu cases, ~4.5 s for the Premiere UI case; a case takes ~6 s with its four snapshots; `--all` took 62 s for 10 cases, 2026-11-29).
- Every snapshot saves, so it first checks that the active project is a fixture copy
  (`output/verify-cutdeck/fixture/copy-*.prproj`) and stops if it is not. The fixture master
  (`fixture.prproj`) is never saved by a replay.

## Prove a Bridge command

A Bridge command id routes only with its own proof in `docs/research/native-proofs.json`
(`cutdeck/native_registry.py`). `prove-native` is the one way to make or remake that proof, and the
only writer of the file and of the PREMIERE_FACTS "Native proofs" table:

```
cdv.py start --label prove        # your own run
cdv.py fixture-copy               # the fixture copy must be the only open project
cdv.py prove-native cmd.timeline.nudge.right.one cmd.sequence.razorateditline ...
cdv.py cleanup --keep-helper
```

- What each id runs is its case in `docs/research/native-proof-cases.json`: a replay-set case or a
  setup of its own, the read-back kind (`timeline`, `save`, `frame`, `checkmark`, `selection`: the
  selected clips, which `timeline` ignores, or `focus`: the window with Premiere's keyboard focus,
  which shows focus moved but not to which panel) and an
  inverse that takes the change back without Undo. An id with no case is REFUSED; add one.
- An id whose effect shows only through another command (`cmd.edit.copy`) has a `follow`: steps
  run after the id's 2 s window (the foreground bracket closes first), then the read. It PASSes only
  if that read changed and differs from the same setup and `follow` on a fresh copy without the id.
  The setup primes the clipboard with other clips, so a copy that did nothing pastes those.
- A case runs on the timeline its setup opens. `"panel": "program"` focuses the Program Monitor after
  the setup by its Bridge focus id (`FOCUS_SPECS`), inside the foreground bracket, and the proof
  records that panel. Prove on the timeline first. Only an id that FAILs there (DID_NOTHING) gets
  `"panel": "program"` and a second run (issue 324 B9c: monitor ids in `program.monitor`).
- Panel focus (issue 324 B4): prove `"uif.window.Program Monitors" "uif.window.Effect Controls"`, restart
  the helper (proofs load at import), then `python tools/premiere/focus_scenario.py` with another
  window in front: Add Edit to All Tracks after each focus must cut only after timeline focus, with
  the foreground kept at every step.
- Put another window in front (the terminal will do). The proof brackets the foreground from before
  the case's `open_sequence` to after the read-back: PASS needs the foreground kept and the read-back
  changed within 2 s. Premiere in front at the start is REFUSED; Premiere in front at the end is FAIL;
  another app in front at the end is INCONCLUSIVE (the user moved it): run that id again.
- REFUSED also when deny.json names the id, the live command table lacks it, any other project is
  open, or the helper's log shows another caller in the last 30 min.
- No Undo or history command runs. After each id the inverse runs and the read-back must return;
  otherwise (or when the setup left an edit) a fresh fixture copy opens, the last id included, so a
  rerun starts clean. The window that was in front gets the foreground back after each copy.
- PASS and FAIL write the id's row (FAIL takes it off the Bridge); INCONCLUSIVE and REFUSED write
  nothing. Each row records the confirmed-effect latency (send to the first read-back that showed the
  change, one helper read included) and the id's wall time, restore included. Evidence:
  `prove-native-<HHMMSS>.json` in the run folder, one per invocation, which each row names.

## Evidence

Each run writes `output/verify-cutdeck/runs/<run_id>/`: `run.json`, one `NN-<command>[-label].json`
per `call` (args, result or error, time), the `shot-*` PNGs, `cleanup.json`, and for a live replay
`replay.json` (each case's verdict, time and diff of diffs) and one folder per case (the snapshots:
`.prproj` saves, `.json` reads, frame PNGs). A `--record` run keeps the saves and reads under
`docs/research/premiere-goldens/pairs/<case>/` instead, beside the goldens. `output/` is
git-ignored. Proof standards:

- Drive the user path: `call` goes through the helper exactly like an agent's `pp.py` call. Never
  call panel internals or fakes.
- Record the action AND the state after it: a `read_timeline` (or `inspect_selection`) after
  every edit, and the undo with a read back to the original.
- For anything visible, `shot <label> --frame` before and after: the frame PNG is what the
  sequence renders (an empty frame renders transparent, which looks white).
- A command's own reply is not proof for menu and key commands: they only post a click or a
  key press. Read the result back.
- `doctor` output belongs in the report: it names the checkout commit the run proved. "(uncommitted
  changes)" means the proof covers the working tree, not that commit: commit before a proof you cite.

## Cleanup

```
cdv.py cleanup
```

Reopens the user's sequence that `start` remembered (a fixture copy opened by `fixture-copy` stays
open: no route closes a project, so ask the user to close it), stops the helper only if this run's
`launch` started it (pass `--keep-helper` to leave it for the user), and closes the run. It never
deletes evidence, never saves the project, and never deletes the scratch sequence (no API can;
`scratch` reuses and resets it next run). It cannot undo edits: undo them yourself during the run.
Run it after every run, failed ones too.

## Frames at many ticks

A script that looks at frames across a cut (ends of pieces, every shot, holds, safe zones) reads
them with `read_frame`, not `export_frame`: from memory it takes p50 38.5 ms against 115.6 ms,
with the same pixels (PREMIERE_FACTS "Transmit plugin"). Open one reader for the whole scan:

```python
from pp import call
from cutdeck.program_frame import read_frame
from cutdeck.transmit_reader import TransmitReader

reader = TransmitReader.open()  # None when the CutDeck Frame plugin is off: every read falls back
try:
    for ticks in ticks_list:
        image, via = read_frame(call, sequence, ticks, reader)  # RGBA PIL image; via "transmit" | "export_frame"
finally:
    if reader:
        reader.close()
```

- It moves the playhead to each tick. A read at the tick the playhead is already on usually gets no
  frame from Premiere and falls back to `export_frame` after a 60 ms wait (pixels are right either
  way), so it only pays when the ticks change: a scan in timeline order (20 frames in 0.79 s vs
  1.88 s, live 2026-12-03), not before/after reads at one tick (`shot --frame`, the replay snapshots and
  `edit_text` keep `export_frame`).
- The sequence must be the one in the Program Monitor (`open_sequence` it first); after switching
  sequences and back, reads fall back until playback runs once.
- No file is written. Save a PNG yourself only for the frames you keep as evidence.
- Count `via`: if every read says `export_frame`, the plugin is off (after a Premiere relaunch,
  check CutDeck Frame under Preferences > Playback) or "Disable video output when in the
  background" is ticked.

## Helpers

- `scripts/cdv.py`: the steps above (`--help` on any step).
- `python -m cutdeck.live_check`: the panel/helper half of `doctor` on its own.
- `python pp.py <command> [key=value ...]`: one command from a terminal, no evidence.
- Route map and limits: `docs/PREMIERE_CONTROL_MAP.md`. Live API behaviour:
  `docs/PREMIERE_FACTS.md` (add a row for anything new you learn live).
