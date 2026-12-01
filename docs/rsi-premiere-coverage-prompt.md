# Loop: reverse engineer Premiere until an agent can drive all of it

How to use it: paste everything below the line into a new Claude Code session in this
repository. Set the parameters before you start.

---

ROUNDS: 2          (start small: Round 1 measures what one probe costs; raise it after that.
                    Stop earlier under "When to stop")
FOCUS: gaps        (gaps | dispatch | dialogs | panels | effect-controls | values | prefs | all)

## Status (update at the end of each round; details in `docs/research/premiere-coverage-rounds.md`)

Done. Don't redo these.
- Round 1 tools (PR #231): the fixture and manifest, `snapshot()` and diff, the catalogue and the
  joined ledger (1,787 rows), the use ranking, and `cdv.py replay` in its offline and `--live`
  forms. `doctor` checks the build and the command-table hash. The menu route needs no input once
  `open_sequence` has run. The idle clock counted the agent's own keys; round 4 fixed that.
- Transitions (PR #232): `read_timeline` counts transitions per track. UXP hands back only nulls,
  so the save gives their times, kind and settings. The three Apply Transition menu commands are
  LIVE-MODELLED. The value inventory covers 118 transitions and 115 effects, read from saves.
- A transition's own settings in place: `premiere_set_transition_setting` (Effect Controls UI,
  input queue). It sets number rows (round 6, PR #232) and dropdown and checkbox rows (round 7,
  PR #233).
- verify-cutdeck: replay, version-aware `doctor`, `features/ledger-*.md` generated from the ledger,
  and three cold runs by subagents.
- Audio transitions (round 8, PR #234): Alignment, Fade Shape and Fade Value set in place.
- Touching clips each keep their own transitions (round 9, user ask, PR #234): `add_transition` `single_sided`.

- Duration read-back (round 10, PR #235): Premiere's timecode digits read from pixels; Duration set in place.

- The replay gives an erroring case the verdict ERROR, undoes it and goes on (round 11, PR #236).

- Rows in closed Effect Controls groups (round 12, PR #237): the command opens the group.

- `set_param` on checkboxes and dropdown indexes (round 13, PR #238).

- Colour params read as [r, g, b, a] and set by `set_param` (round 14, PR #239).

- `premiere_dialog` fills number fields of any dialog in `docs/research/premiere-dialogs.json` (round 15, PR #240).

- `premiere_dialog` popup and checkbox fields (round 16, PR #241).

- The helper-side fake for the menu route (`tests/fakes/premiere_input.py`, round 17, PR #242): the
  offline replay runs every menu-route case through the real helper code on it.

- The helper-side fake for the dialog part of the Premiere UI route (`tests/fakes/premiere_dialogs.py`,
  round 18, PR #243): every `premiere_dialog` case runs offline on the measured dialog layouts.

- The helper-side fake for Effect Controls (`tests/fakes/premiere_effect_controls.py`, round 19,
  PR #244): every `set_transition_setting` case runs offline. Every replay case now runs offline,
  through the UXP fake, the kept save pairs, or a helper-side fake.

- GAP batch 1 (round 20, PR #245): 10 menu commands modelled live and replayed (Enable, Clear, labels,
  markers, Mark In, time interpolation). LIVE-MODELLED 7 -> 17.
- GAP batch 2 (round 21, PR #246): 17 more (all 16 labels, Cut, Mark Out, Mark Selection, Clear In and
  Out). LIVE-MODELLED 17 -> 34. Group is UNSEEN (family `gap-unseen`).
- GAP batch 3 (round 22, PR #247): 15 more (Link, frame holds, Ripple Delete, Lift, Extract, Add Edit
  to All Tracks, range markers, Clear In / Out / Selected Marker, Paste, Paste Insert, Make
  Subsequence); `prproj_reader` reads clip links. LIVE-MODELLED 34 -> 49.
- Key route replay and fake (round 23, PR #248): 5 key commands (clip volume up / down, slide, slip,
  ripple trim to playhead) and Mark Clip modelled live; the menu fake runs `key_command` cases too.
  Every route with a replay case now runs offline. LIVE-MODELLED 49 -> 55.
- GAP batch 4 (round 24, PR #249): Graphics and Titles > New Layer (Text, Vertical Text, Rectangle,
  Ellipse, Polygon) and Align to Video Frame (Left, Top) modelled live. LIVE-MODELLED 55 -> 62.
- GAP batch 5 (round 25, PR #250): the rest of graphics Align (Video Frame, as Group, to Selection)
  and Distribute, 20 items. Selecting every layer is Edit > Select All with focus `program`.
  LIVE-MODELLED 62 -> 82.
- View state (round 26, PR #251): Playback and Paused Resolution (8 items) modelled live with a
  `restore` step in place of Undo. The reader reads the resolutions, and `menu.items` reads check marks.
  View toggles kept in Prefs, Workspaces, Window > Mode > Export / Import and Window > Projects are now
  REFUSED-by-rule (read-only rule). LIVE-MODELLED 82 -> 90, GAP 600 -> 551.
- Menu check marks in the snapshot (round 27, PR #252): Display Mode (Alpha, Red, Green, Blue,
  Comparison View) modelled live by its check mark; the Window lists named after sequences and
  projects fold into one ledger row each. LIVE-MODELLED -> 95, GAP -> 542.
- Ledger clean-up (round 28, PR #253): translator notes (`#{comment}...`) stripped from menu paths,
  and `menu:` rows merged into the command they duplicate (goldens carried across). Help, Preferences,
  Keyboard Shortcuts, About, Team Project and Edit in Audition / Photoshop are REFUSED-by-rule.
  GAP -> 493, REFUSED-by-rule -> 182.
- GAP batch 7 (round 29, partial): Add Color Reference Marker modelled live; Linked Selection and
  Ripple Sequence Markers are Prefs keys, so REFUSED-by-rule. Live work stopped after 3 cases (the user
  was at the machine). LIVE-MODELLED -> 96, GAP -> 489, REFUSED-by-rule -> 184.
- Round 30 (PR #275): the replay compares project items as a set.
- The rest of batch 7 (round 31): Redo and three toggles (Show Through Edits, Selection Follows
  Playhead, Copy Paste Includes Sequence Markers) modelled, 5/5 runs each. Consolidate Duplicates,
  Generate Source Clips, Breakout to Mono and Mark Split > Video In did nothing, checked in the raw XML
  (family gap-did-nothing). LIVE-MODELLED -> 100, DID-NOTHING -> 7, GAP -> 481.

Open, in order.
1. A tool round before the next batch: `fixture-copy` checks the fixture media first
   (`fixture.ready_media`), since a missing clip blocks every new copy on Link Media (round 31). Give a
   case on another sequence its own baseline. Measure which check marks follow the selection, then
   decide whether Remove Unused's Undo check leaves them out (family gap-undo-menu).
2. The GAP queue: 481 commands, and 14 LIVE commands still without a model (most are view-only:
   Match Frame, Select All, next-edit navigation; or need a source clip: Overwrite). Take the next batch from the no-dialog Clip / Sequence / Edit /
   Markers menu items on the no-input menu route; record each in a replay family with its fake rule.
   A DID-NOTHING result is checked against the raw saved XML before it is believed (round 20:
   Frame Blending changed the save, the reader missed it).
   Open from batches 2-3: Clip > Group did not reproduce (Node IDs in round 21, no change in round 22;
   round 31 found that a command that does nothing to a clip adds a Node ID too): find what Group needs; Fit / Fill frame need media of another size. Arrange needs the reader to tell
   shapes apart (UNSEEN today).
   Window > <panel> items open or close panels, which changes the user's workspace layout: that is
   the user's call. Display Mode > Multi-Camera and the two waveform modes need a multicam sequence
   or source audio in the fixture.
3. The user's choice, still open: whether to install the Control Surface plugin.

## Goal

Any agent working through the CutDeck helper (`python pp.py <command>`) should be able to
do anything a person can do in Premiere Pro, and know exactly what each action changed.

Don't build one command per menu item. Premiere already has one command system underneath
its menus, shortcuts and Control Surface. A menu click, a key press and a native command id
all reach the same internal command. Map that layer once, and learn each command's model:

- **Preconditions:** focus, selection, track targeting, playhead and In/Out that it needs.
- **Effect:** what it changes in the project, found by diffing the state before and after.
- **Undo:** what one Undo restores, which should be the whole change.
- **Cost:** how long it takes, and how long it holds the user's mouse or keyboard.

Commands are half of it. The other half is values: everything a person sets in a panel
after the command has run. Effect Controls is the main case. An agent can add a transition
today and then can't touch it; a person opens Effect Controls and sets its duration,
alignment and the transition's own settings. Every value a person can set there must be
readable and settable by an agent too (method 6).

The deliverable is that model for every command, and for every panel value, plus a small set of generic commands that
can run any of them. It also includes a verification skill that re-proves all of it later,
in one run, so the next session can tell what still works. A command counts as covered when
its model is measured and the skill can replay it. Having been called once is not enough.

## Raw material (start here, not from the docs that summarise it)

- **The binaries.** `Adobe Premiere Pro.exe` and its DLLs: the command-id tables, string
  resources, dialog templates, the third-party allow-list JSON (PREMIERE_FACTS row 269) and
  the `.kys` key-command names. Read them with the `rea` MCP server; load the
  `reverse-engineer-anything` skill before the first call. Use only its readers of files on
  disk (see Limits for the tools that are off limits).
- **The live command catalogue:** the Win32 menu (`GetMenu`, 478 items with ids) and the
  user's active `.kys`. The Control Surface `GetCommandRef` list (1,417 commands) was read
  on 26.5.2 on 2026-10-16 and its file is gone: `output/native-cutter-spike/live/` does not
  exist in this checkout. The only `commands-*.json` files found are under
  `harness-temp/`; check whether they are that live read or the harness's own output before
  using them. The installed Premiere is now 2027. Rebuild the catalogue in Round 1 from the
  menu and the binary, and treat 1,417 as a lead, not a count.
- **Premiere's own state, as Premiere writes it:** the saved `.prproj` XML (diff it with
  `cutdeck/save_diff.py`), the preferences files on disk, the History panel's entry names,
  and frames it renders (`premiere_export_frame`).
- **What editors actually do:** `output/premiere/premiere_commands.jsonl` and the workflow
  logs in `projects/*/`. These say which commands matter, so the queue follows real use.

`docs/PREMIERE_CONTROL_MAP.md` and `docs/PREMIERE_FACTS.md` say what has been proven so far.
Check them against the raw material, and don't treat them as the inventory.

## Methods

1. **Join by internal command, not by surface.** Match each menu id, key binding and native
   command to the same entry, using names in the binary's string tables, the shortcut text on
   menu items, and a live check that two routes give the same diff. The ledger
   (`docs/research/premiere-coverage-ledger.json`, with a short `.md` summary) has one row per
   internal command, and every route to it is listed in that row.
2. **One state snapshot, one diff.** Build `snapshot()` once:
   - a full `premiere_read_timeline` with params
   - the project list
   - a save of a scratch copy, read by `prproj_reader` and diffed by `save_diff`
   - a rendered frame at fixed times
   - the History panel's last entry, read from pixels with OCR

   Each command's effect is `diff(snapshot before, snapshot after)`. Its Undo check is
   `diff(before, after Undo) == empty`. A command that returns and leaves an empty diff is
   recorded as DID-NOTHING. Verification is the same code for every command; nothing is
   written by hand per command.
3. **Fixed fixture.** Use one scratch project, built by a script from footage already in the
   repo or on the scratch drive. It has known sequences: one simple, one layered (V1 to V4
   with Graphics, effects and captions), one multicam and one nest. Every probe starts from
   a fresh copy of it, so runs can be compared. This repo has no standing verify project
   today; this fixture becomes it. Keep the build script and a manifest of what the fixture
   holds in the repo. Create it with `premiere_create_project` (LIVE 2026-11-26: the new
   project becomes the active one, and the project open before stays open). Build it once,
   save it, and copy the file for each probe. How a copy gets opened, and whether that
   leaves the user's project open and untouched, has no FACTS row: prove it as Round 1's
   first live step. Before any save, check that the active project's path is a fixture
   copy, and stop if it is not.
4. **Find preconditions by experiment.** For each command, run it under a small grid of
   states: which panel has focus, what is selected, which tracks are targeted, where the
   playhead is. Then cut the grid down to the precondition set that actually decides the
   effect. That set is the command's contract, and the generic command sets it up first.
5. **Dialogs and panels.** Premiere draws its own UI, and UI Automation can't see it. For
   each dialog:
   - take its field order and labels from the dialog templates and strings in the binary
   - confirm them live: Tab order, pixel read-back, OCR (`cutdeck/ocr.py`)
   - then look for a route with no dialog at all. Many dialog values are also stored in the
     `.prproj` or prefs (donor and import routes) or reached by a UXP member, and those
     routes beat driving the dialog.

   Build one `premiere_dialog` command that fills any dialog the ledger describes. Don't
   write a separate filler for each dialog.
6. **Effect Controls: every value, for transitions and effects.** What is proven today:
   - Effect parameters and keyframes on a clip: `premiere_set_param` (UXP, LIVE).
   - Transitions: UXP adds and removes a video transition, and `AddTransitionOptions` sets
     duration, start or end, single-sided and alignment only when adding
     (`premierepro.txt:28-35`, `:735-737`). The typings show no member that reads or
     changes a transition already on the timeline, and none that adds an audio transition.
     `premiere_read_timeline` counts transitions per track, and their times and settings
     come from the save.

   The gaps that started this (read a transition, change one in place, its own settings) are
   closed for video transitions. See Status for what is left, audio transitions first.

   - **Inventory by reading, not from memory.** For each of the 118 transitions and each
     effect family, put it on the fixture, select it, and take what Effect Controls shows
     (screenshot, OCR) and what the saved `.prproj` stores for it. The ledger gets one row
     per value: the object, the label in Effect Controls, the name in the `.prproj`, the
     type and range, and every route that sets it.
   - **Find the route in this order** and stop at the first that works: a UXP member; a
     patched `.prproj` brought in by `premiere_import_sequences` (a patched Motion Scale
     read back this way, issue #130); an effect preset file, if a probe shows Premiere
     imports one (a lead, not proven); the Effect Controls UI itself (click the row, type
     the value, read it back with OCR, as `premiere_restyle_text` does for the Text row).
   - **Read first.** Make `premiere_read_timeline` report each transition (kind, track,
     position, duration, alignment) and extend `prproj_reader` to its settings, before
     building any write. A write with no read-back is not covered.
   - **Verify like a command:** the saved `.prproj` holds the new value, a frame rendered
     in the middle of the transition changes as expected, and one Undo restores it. The
     offline tier checks the reader on the kept pairs.
   - **One generic command, not one per effect:** extend `premiere_set_param` (or add one
     `premiere_set_transition`) so it takes any ledger row and picks the row's best route.
7. **Watch the version.** Re-run the catalogue and the binary read on every Premiere update
   (27.0, the 27.1 Beta). Diff the command tables, re-probe whatever changed, and record it.

## Verify offline first, then live

Verification has two tiers. The offline tier runs first and must pass before any live run.

**Offline tier: no Premiere, no helper, no panel.** It runs any time and takes nothing from
the user. It checks:

- The ledger, the skill's `features/` files and the `cutdeck/driver_commands.py` table agree.
- Every live probe keeps its before and after `.prproj` saves. `prproj_reader` and
  `save_diff` must turn each kept pair back into its recorded golden diff. This catches a
  change in the reader, the diff or the snapshot code.
- The generic commands run against a fake. `tests/fakes/premiere.cjs` fakes the panel's UXP
  side only. The menu, key and Premiere UI routes live in the Python helper, and their
  tests patch `menu.invoke` and the key sender one test at a time. Round 1 builds one
  shared helper-side fake that holds each measured precondition, so a command run with the
  wrong focus or selection does nothing in the fake too. `tests/fakes/premiere_input.py` is that
  fake for the menu route (round 17), `premiere_dialogs.py` for dialogs (round 18) and
  `premiere_effect_controls.py` for Effect Controls (round 19); the key route runs on the menu fake
  (round 23).
- The build and command-table hash read from the exe on disk match the ledger's.
- The fixture built by the script reads back (`prproj_reader`) as its manifest says.

**Live tier: the fixture project open in Premiere.** It runs only what the offline tier
cannot decide: whether Premiere still does what the model says. A probe, a golden diff and
a gold action are live by nature.

The offline tier proves CutDeck against the recorded model. It does not prove Premiere.
So each ledger row records which tier last proved it, and when. After a Premiere update,
every row is offline-only until its live replay passes again.

The pair check needs pairs, and only live probes make them. The offline replay reports how
many pairs and commands it checked. A run that checked none is not a pass.

Measure in Round 1 how large the kept `.prproj` pairs are. Keep them in the repo with the
golden diffs if they are small; otherwise keep them under `output/` with their hashes in
the ledger.

## Leave a verification skill behind

Follow pstack's `create-verification-skill` standards: read
`C:\Users\thana\.claude\plugins\cache\cursor-plugins\pstack\0.15.48\skills\create-verification-skill\SKILL.md`
and its Claude Code adapter. Pstack names `.cursor/skills/`; this repo uses `.claude/skills/`.
Don't generate a second skill. `.claude/skills/verify-cutdeck/` already drives this stack,
and one Premiere with one panel on port 7891 can't serve two skills that each assume they
own it. Bring `verify-cutdeck` up to the pstack standard and extend it:

- **The ledger is the source.** Generate the skill's `features/` files from the ledger, one
  file per command family. Use pstack's four headings: `Sub-features`,
  `How to get to it (user POV)`, `Driving it with cdv.py` and `Gotchas`. The
  preconditions found by the experiment go under Gotchas. A test fails when `features/` and
  the ledger disagree, so the map can't drift from the model.
- **A replay step:** `cdv.py replay --live [--family F | --all]`. It runs every LIVE-MODELLED
  command on a fresh fixture copy and compares each snapshot diff and Undo diff to the
  recorded golden diff. It reports PASS, CHANGED (with the diff of diffs) or DID-NOTHING
  for each command, and the median time against the recorded one. It is the regression
  check after a CutDeck change and after a Premiere update.
- **Two tiers, one step.** Plain `cdv.py replay` runs the offline tier above with Premiere
  closed. `cdv.py replay --live` runs the offline tier first, stops if it fails, and then
  runs the live replay on the fixture.
- **Doctor knows the version.** `cdv.py doctor` also reports Premiere's build and the hash
  of its command table. If they differ from the ledger's, it says which commands need a
  re-probe before anyone trusts a replay.
- **Evidence survives cleanup.** Golden diffs live in the repo next to the ledger; each
  run's evidence goes to `output/verify-cutdeck/runs/<run_id>/`. Cleanup removes the
  fixture copies and the processes it started, never either of these. Check that the
  evidence is still there after cleanup.
- **Upkeep:** each round ends by running the family's live replay. After a Premiere update, or
  at the end of the loop, run pstack's `maintain-verification-skill` pass on `verify-cutdeck`
  (its source wave per feature file, and one live pass over every feature).

Before handing over, prove the skill the way `create-verification-skill` step 4 says: a
fresh subagent with no part of this conversation, given only the skill, runs launch,
doctor, the offline replay, one family's live replay and cleanup end to end. Fix whatever it trips on, and run it
again.

## Settle choices by experiment

Where an experiment can decide between options, build the smallest version of each, measure
them on the fixture (at least 5 runs each, median and spread, answers diffed equal first),
and recommend the one that measured best. Choices of this kind include:

- How to run an internal command: WM_COMMAND to the menu, key press, or the Control Surface
  plugin (if the user installs it). Compare speed, how often it works, and whether it needs
  focus.
- Whether the menu route is free of user input. Timeline commands follow panel focus. Find
  out whether setting that focus needs Premiere in the foreground, which interrupts the
  user even with no key press. A route counts as no-input only after this passes.
- Whether the idle check (`GetLastInputInfo`) counts the agent's own key presses as the
  user's. If it does, compare against the times of the agent's own sends.
- The snapshot recipe: the cheapest set of reads that still catches every change the full
  snapshot catches on the probe set. Measure what each part of the snapshot costs and what
  it catches.
- A dialog against the `.prproj` donor route against a UXP member, for each dialog value.
- History-panel OCR against the `.prproj` diff as the "did it happen" signal: how fast each
  is, and how often each is wrong.
- Polling for a condition against a fixed wait after structural edits: the shortest poll
  that never returns a short read.
- How strict the live replay compares. An exact diff match flags noise such as GUIDs, timestamps
  and render jitter; a loose one misses real changes. Run the replay twice with nothing
  changed to measure the noise, plant a known change, and keep the strictest rule that
  passes the first and catches the second.
- How long a full live replay takes against how many commands it covers. Measure it, then
  propose a quick set for after each change and a full set for after an update.

Don't argue any of these from first principles.

## Rounds

**Round 1 builds the tools.** It changes no command. It builds:

- the fixture (the standing verify project), `snapshot()` and `diff`
- the command catalogue, rebuilt on the installed Premiere, and the joined ledger from
  every raw source
- the ranking of commands by real use
- `cdv.py replay --live`, run once over the commands that are already LIVE, so their golden
  diffs are the starting line
- `cdv.py replay`, run with Premiere closed on the pairs that run kept
- the two input experiments (menu route, idle check), since the input queue depends on them

Build everything that needs no Premiere first: the ledger, the catalogue's binary half,
the fixture script, `snapshot()` and `diff` against saved files. Ask the user for the go to
use Premiere only when that work is done.

Report the totals by status: LIVE-MODELLED, LIVE, DID-NOTHING, REFUSED-by-rule, GAP and
lead-only.

**Each later round:**

1. Take the next family from the ranked queue.
2. Write down before running: what each command should change, the pass line, and what
   result would show you were wrong.
3. Probe on fresh fixture copies: precondition grid, snapshot diff, Undo diff, timing.
   Add a `docs/PREMIERE_FACTS.md` row for each probe, failures included.
4. Run the commands through the generic commands, extending them if the family needs it:
   a row in `cutdeck/driver_commands.py` and family code in `cutdeck/commands/`. Each
   generic command sets up its preconditions, checks what is in front of it before every
   step and stops at the first mismatch. It returns its diff with the answer.
5. Prove: `node --test tests/*.cjs`, `python -m pytest`,
   `tests/cutdeck_route_proof.test.cjs`, then a live run through `pp.py` with
   `verify-cutdeck`.
6. Record: the ledger rows, the golden diffs, the regenerated `features/` file,
   `PREMIERE_CONTROL_MAP`, and an `.owner/memory/` note (`owner-memory` skill) on what was
   tried and when to retry. Then run `cdv.py replay --live --family <family>` and check
   that it passes.
7. Improve the loop: one sentence on what would make the next round faster or surer.

A round that improves a tool (snapshot, fixture, precondition search) counts as progress.
A tool change and a command change never share a round.

## What shows it is right (none of it is the agent's own claim)

- **The user's hand as gold.** For a sample of commands in each family, ask the user to do
  the action by hand on the same fixture copy. Their `.prproj` diff must equal the agent's.
  Keep these pairs as regression cases.
- **Premiere's own records:** the History panel names the action that ran, the saved
  `.prproj` holds the change, and Undo returns the diff to empty.
- **Premiere's renders:** the frame Premiere renders shows the change, compared pixel by
  pixel against the frame from before.
- **Routes agreeing:** where two routes reach one command, their diffs on the same fixture
  are equal.
- **A cold re-run:** a fresh session given only `verify-cutdeck` runs `cdv.py replay --live` and
  gets the recorded diffs.
- **A planted break:** break one modelled command on purpose (in a scratch branch). The
  replay must report it CHANGED or DID-NOTHING. A replay that still passes proves nothing.
  Do the same for the offline tier: break `prproj_reader` or `save_diff` on purpose, and
  the offline replay must fail.

## Limits (all of CLAUDE.md applies)

- Reverse engineering here means reading files and watching the UI from outside. Don't patch
  Premiere, inject code into its process, force feature flags, or pose as a first-party
  plugin. Premiere's built-in MCP server and `hSLScripting` stay off limits, whatever the
  binary shows.
- The `rea` server also offers tools that attach to a running process. Never point these at
  Premiere: the Frida tools (`start_frida_session`, `instrument_with_frida`,
  `load_frida_script`), the debuggers (`start_gdb_session`, `start_rizin_debug_session`),
  `observe_native_calls`, `trace_native_values` and `capture_process_scenario`. Don't
  decompile code either: read strings, resources and tables only (user, 2026-11-29).
- Never use the AI Assistant (`premiere_assistant_ask`): it spends the user's Adobe credits.
- Never write an Adobe API from memory (CLAUDE.md rule 2). Cite the FACTS row or the
  `reference/adobe` line in each change.
- Never run quit, close, open, import, export or save-as dialogs on the user's projects.
  Never export unless the user asks. Work only on fixture copies.
- Premiere is shared with other sessions. Read the live helper's command log for other
  callers before any helper restart, panel reload or project open.
- Work in your own git worktree cut from master. Open pull requests and don't merge them.

## Choices the user has made (2026-11-29)

- **Mouse and keyboard: no asking per probe.** Split the commands by route.
  - No-input routes (UXP, and the menu through `WM_COMMAND` once its experiment passes) run
    any time on the fixture.
  - Input routes (key presses, Premiere UI, dialogs) go into a queue. The queue runs by
    itself only while all three hold: the active project is a fixture copy; the live
    helper's command log shows no other session; Windows reports no input from the user
    for 5 minutes. Check all three again before every step. Stop at the user's first
    touch, go back to no-input work, and try the queue again later.
- **Preferences, workspaces and keyboard layout: read only.** If a probe needs one changed,
  ask for that one change.
- **Family order: real use first,** unless the user names a family they want sooner. The user has named one: Effect Controls
  on transitions and effects (method 6). It is the first family after Round 1. Show
  both rankings in the Round 1 report.
- **Gold actions: one batch at the end of each round,** 3 to 5 actions, listed in the
  round's report with the fixture copy to use.
- **Where verification runs: offline first, then live on the fixture project** (see
  "Verify offline first, then live"). Opening the fixture changes the active project
  under the user, so ask for the go once per session, before the first live run. `verify-cutdeck`'s
  scratch-sequence mode stays as it is for the checks it already does; it cannot carry the
  replay, because the only save command saves the user's real project.
- **How often:** the offline replay after every CutDeck change. The live quick set after a
  change to a command's live route. The full live replay and the
  `maintain-verification-skill` pass after each Premiere update. Fix the two live sets once
  Round 1 has timed a replay.
- **Binary reading: strings, resources and tables only. No decompiled code.** The loop
  needs ids, names, labels and dialog fields, which are data; preconditions and effects
  come from the experiments. If a command that matters in real use has an id but no name
  in any table and no experiment can trigger it, list it in the report and ask about
  those commands only.

## Choices still open (measure what each costs, then ask)

- Installing the native Control Surface plugin (admin rights, a Premiere restart). Not
  installed for now. Bring the list of commands that only it reaches and what it saved in
  the run-route experiment.

## When to stop

- ROUNDS rounds are done.
- Two rounds in a row add no LIVE-MODELLED row. Then say what blocks them.
- The next step needs the user: an open choice, the go to open the fixture, gold actions,
  or Premiere free of other sessions.
- The input queue has waited a whole round with no idle window and no no-input work is
  left.

## Final report

- Coverage before and after, counted by internal command and by status.
- One row per round: the family, the preconditions found, the commands modelled, the median
  time, the external check that passed, and the pull request.
- The experiment results, each with its recommendation and the numbers behind it.
- The verification skill: what `verify-cutdeck` gained, the last offline replay (pairs and commands checked) and the last full live replay (PASS,
  CHANGED and DID-NOTHING counts, total time), the result of the cold run by a subagent, and
  the planted break caught.
- The top 10 commands still not modelled, each with its blocker and the next probe to try.
- The questions for the user.

Report DID-NOTHING results, failed probes and unresolved experiments as plainly as the wins.
