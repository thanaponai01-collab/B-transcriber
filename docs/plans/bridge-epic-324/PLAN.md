# CutDeck Bridge epic (#324): plan

Goal: agents drive more of Premiere in the background through CutDeck Bridge. Each action costs
about one host tick (10 ms), takes no foreground and no input, and the routing table holds no
command without its own live proof.

This file is the plan. It builds no feature. The evidence behind each claim is in
[evidence/](evidence/), the measured facts are in [grounding.md](grounding.md), the design notes
are in [design/](design/), and the decision log is [decisions.tsv](decisions.tsv). Probe code is in
[probe/](probe/). It is throwaway and never merges as product code.

## What changes

- **A retried command can run twice today. C1 fixes that first.** When the pipe closes before a
  reply, `native_bridge.py:54` raises `unavailable`. `native_routes.py:149` treats `unavailable` as
  "the Bridge got no request", so it sends the same command again through the menu route. The
  first copy may already have run.
- **Commands move into a typed registry with proof status.** Today routing reads a dict of 62 ids,
  and none of them has a proof record (gate 1: 62 of 62 fail). B1 imports the 2026-12-03 gap-probe
  verdicts as proofs marked `foreground: unasserted`. B3's harness then re-proves each id with the
  foreground asserted.
- **One deny file serves every route.** Today `menu.py`, `keys.py`, `ledger.py` and the plugin's
  `neverRun` each hold their own deny list, and they disagree: the menu route allows File > Save,
  the key route denies it. 45 of 108 must-deny ids pass `neverRun` (gate 2), among them Save, Close
  Project, Clear History, Undo, the render commands, mask tracking, Generative Extend, Enhance Speech
  and caption translation. Native Undo
  leaves the routing table. It runs only against a receipt from a confirmed change. The menu's
  Edit > Undo, which a dozen command replies name as the way back, keeps working.
- **One harness proves each command and writes the proof.** A new route costs one harness run, not
  a hand-built probe.
- **Panel focus stops taking the foreground.** `uif.window.<Panel>` through the Bridge moves
  Premiere's focus while it stays in the background (probe b).
- **The plugin reaches v0.2.** It caches the command table, adds a `batch` verb that is not atomic
  (probe c), adds ColorGrade verbs (probe a) and pushes events on a second pipe (probe d and the
  arena).

**How this run read step 3 of the brief ("build the lever").** The two guardrail gates exist now as a
measuring script, `evidence/guardrail_baselines.py`, and the 27.0 command-table fixture beside it.
The script prints the trunk failing numbers. The gates become tests in B1 and B2, and the proof
harness is B3. This run did not add them to `tests/` on its own. A test that fails on trunk would
break CI, and the brief asked for a plan, not features.

## Probe results (2026-12-03, Premiere 27.0.0.88, scratch copy `copy-20261203-134306`)

| Probe | Verdict | What was observed | Evidence |
|---|---|---|---|
| a. Suite3 and ColorGrade | VERIFIED for reads | A test build registered as `ControlSurfaceSuite` 3 loads beside v0.1. The host gave a ColorGrade ref (error 0). The Adjust operation lists 19 float parameters (`ColorGrade.ColorContrast.Contrast`: 0 to 2, default 1, step 0.01). On an ungraded clip the active operation is Unknown, and the zone reads fail with kSPBadParameterError. No value was read or written on a graded clip. | `evidence/probe_a.json`, `evidence/probe-lifecycle-5116.jsonl` |
| b. Panel focus | VERIFIED: the family lives | With Premiere in the background, `cmd.run global uif.window.<Panel>` moved Premiere's focused HWND in 4 to 14 ms, and the OS foreground window did not change (11 of 11 calls). Add Edit to All Tracks cut only after Timelines focus: Program 1→1, Timelines 1→2, Effect Controls 2→2, Timelines 2→3. Catches: the bare `uif.window.Timelines` switched to the next sequence when a timeline already had focus. `Timelines.0.0` and `Program Monitors.0.0` did not move focus. `Color Controls.0.0` opened a floating panel window. `open_sequence` changed `GetLastInputInfo`. | `evidence/probe_b2.json`, `evidence/probe_b.json` |
| c. Batch | VERIFIED, and **not atomic** | 50 no-op verbs took 15.6 ms in one tick against 520 ms as single calls. 15 Lumetri deltas took 11.8 ms, and the inverse batch restored all 15 exactly. When verb k fails at the host (sdk_error 1348563565), the verbs before it stay applied. With stop-on-error, 3 of 4 faders stayed changed. A read in the same tick does not see a mixer write, but the next tick does. `cmd.run` spends 2 to 5 ms inside the tick scanning 1,486 rows. | `evidence/probe_c.json` |
| d. Callbacks | VERIFIED, with one open question | `Update()` runs on a thread pool: 4 threads at idle, 12 in playback. Premiere's UI thread is 42984. Callbacks seen: `SetTimeDisplay` about once per frame from up to 9 threads; play, stop and record state on the UI thread; mixer config and selection on the UI thread; mixer channel state, automation mode and component parameter on thread 16492; Lumetri `ModeChanged` and `AllChanged` on the UI thread; plugin `Suspend` and `Resume`. Not seen: `ParameterValueChanged`, ColorGrade callbacks, `AppModeChanged`, marker callbacks. The plugin's own mixer writes fire no callback. **Open:** whether two `Update()` calls overlap (the smallest gap seen was 7.2 ms). | `evidence/probe_d.json`, `evidence/probe_d_threads.txt` |

The probe build passed all 21 synthetic-host checks of v0.1 before it went live
(`output/native-cutdeck-probe/harness-proof.txt`). It is installed beside v0.1 as
`CutDeckBridgeProbe.acsrf`, with a hash receipt, and `probe/uninstall-probe.ps1` removes it.

### What the issue got wrong

- **"10.45 ms median per action".** That figure is 50 back-to-back no-op `host.info` calls, which
  wait one tick each. The measured idle tick is p50 10.35 ms and p95 11.30 ms (953 samples). An
  action's *effect* still needs a read-back on a later tick, which took up to 2 s for track commands.
  The plan measures dispatch and confirmed effect separately.
- **"23 already-observed gap-probe commands".** PREMIERE_FACTS:437 lists 21 working ids. 2 of them
  are already routed and 2 were shelved because their state cannot be read back. The issue's list also
  names ids the probe never ran (`nudge.left`, `roughcut.add*audiotrack`, `joinallthroughedits`).
- **"Atomic batch".** Probe c shows it is not atomic. The verb is named `batch` and documented as
  ordered and non-atomic.
- **"Last foreground dependency".** Since #325, the timeline is focused by `open_sequence`, which
  needs no foreground. `keys.run_focused` still calls `_bring_to_front` afterwards
  (`keys.run_focused`), and every other panel goes through the key route, foreground first. B4
  removes both for the native route.
- **"Suite3 upgrade".** In the 27.0 headers `ControlSurfaceSuite1`, `2` and `3` are one struct. The
  change is a registration version and a real `GetColorGradeRef`, not a new layout.

## PR ids in landing order

| # | PR | Depends on | Risk it retires |
|---|---|---|---|
| B0 | This plan and the probe evidence (docs only) | trunk | the four premises |
| C1 | Client error taxonomy: `lost`, `busy` loop, read deadline | trunk | a command run twice; a hung client |
| S1 | Plugin lifetime fixes: no wait without a deadline; reference-counted bridge | trunk | Premiere freezing or crashing on Disconnect |
| B1 | Typed native registry and per-id proof gate | trunk | unproven ids in the routing table |
| B2 | One deny file for every route; Undo by receipt only | B1 | a denied class reaching any route |
| B3 | `cdv.py prove-native`: one rerunnable proof per command | B1, B2 | hand-built probes; proofs with no foreground check |
| B3b | Re-prove the 58 other imported ids with the foreground asserted | B3 | the zero-theft claim resting on unchecked runs |
| B5 | Plugin v0.2 dispatch: cached index, generated deny list, table hash, overlap counter | S1, B2 | tick stalls; overlapping ticks |
| B7 | ColorGrade verbs (Suite3 registration) | B3, B5 | values on a graded clip |
| B10 | Event stream on a second pipe | B5 (its overlap number), TLA+ model | polling; a callback crashing Premiere |
| B4 | Background panel focus for the native route | B3 | foreground theft |
| B6 | `batch` verb and `to` setters | C1, B5 | 15 tweaks as 15 ticks |
| B8 | `multicam_cut` on the Bridge | B3, B4 | 2 foreground grabs per angle switch |
| B9a-c | Family proof batches: timeline (10), color (8), audio and QC (6) | B3 (B9b also B7) | routes nobody proved |
| B11 | Mixer components, meters and automation | B6, B10 | DSP control |
| B12 | `Navigate` and the rest of the transport actions | B3, B5 | small gaps |

The order puts the two bug fixes and the gates first (C1, S1, B1, B2, B3). S1 comes from the TLA+
model, which found a freeze and a use-after-free path in today's plugin. Next come the riskiest live
unknowns: overlapping ticks and dispatch cost (B5), graded-clip values (B7), and callback
concurrency inside Premiere (B10). Features that only spend proven ground come after them.

```mermaid
graph LR
  trunk --> B0 & C1 & S1 & B1
  B1 --> B2
  B1 & B2 --> B3
  S1 & B2 --> B5
  B3 & B5 --> B7
  B5 --> B10
  B3 --> B4
  C1 & B5 --> B6
  B3 & B4 --> B8
  B3 --> B9a & B9c
  B3 & B7 --> B9b
  B6 & B10 --> B11
  B3 & B5 --> B12
  B3 --> B3b
```

**Trunk-only:** B0, C1, S1, B1. B2 adds its deny test on top of B1's registry, so they land in that
order. B5 needs S1 and B2. B6 needs C1's client fixes because its partial replies use `lost`.

**Live work runs one PR at a time.** There is one Premiere. Code and reading fan out: B9a to B9c
are written in parallel worktrees, one family each, and proved one after another on one scratch
copy. Every plugin PR (S1, B5, B6, B7, B10, B11, B12) needs an admin reinstall and a Premiere restart,
which the operator approves. Land them in the order above so that each install carries one change.

**Operator approval inside live boxes.** Any box that sends Undo, a history step, or a command while
a second project is open waits for the operator's OK. They are marked **(OK)**.

**Review-gated** (an interaction changes, so the operator reviews before merge): B2 (the menu route
refuses more, and Undo moves behind a receipt), B4 (focus behaviour), B8 (`multicam_cut`).

---

## C1. Client error taxonomy

- [ ] **Depends on:** trunk.
- [ ] **Files:** `cutdeck/native_bridge.py`, `cutdeck/native_routes.py`,
  `tests/test_native_bridge.py`.
- [ ] **One change:** errors follow the table in
  [design/protocol-architect.md](design/protocol-architect.md) section 4.
  - A pipe that closes after the request was written raises `lost`, not `unavailable`. `lost` is not
    in `FALLBACK`, so the menu route never re-runs a command the Bridge may have run.
  - `ERROR_PIPE_BUSY` from `CreateFile` loops on `WaitNamedPipe` until the deadline, then raises
    `busy`. `busy` leaves `FALLBACK`: the menu fallback takes the foreground, and waiting is cheaper.
    `FALLBACK` keeps only `unavailable` (the pipe is absent).
  - The reply read has a deadline of `timeout_ms` plus 1 s. Today a running job can block the read
    with no limit.
- [ ] **Visible result:** a helper call whose pipe closes mid-reply reports `lost` and does not fall
  back to the menu.
- [ ] **Unit:** against a Python fake pipe server (the plugin's serve mode cannot misbehave on
  purpose), three cases:
  - a server that closes after reading the request gives `lost` and no menu call;
  - a server that never replies gives `lost` within the deadline;
  - a second client while one is connected gives `busy` after the loop.

  Trunk baseline: the first case gives `unavailable`, then a menu call (read from
  `native_bridge.py:54` and `native_routes.py:149`; a test proves it before the fix). Failing number:
  any menu call after a written request.
- [ ] **Live:** none. The cases need a server that misbehaves on purpose, so the harness covers them.
- [ ] **Perf:** none.

## S1. Plugin lifetime fixes

- [ ] **Depends on:** trunk.
- [ ] **Files:** `tools/native-cutdeck/CutDeckBridge.cpp`, `tools/native-cutdeck/ProbeHost.cpp`,
  `tools/native-cutdeck/README.md`, `cutdeck/native_bridge.py` (maps `still_running` to `lost`).
- [ ] **One change:** the two fixes from [design/events-tla.md](design/events-tla.md).
  - F2: the pipe thread never waits without a deadline. Today the wait after a failed expire claim
    has neither a deadline nor a `stopping` check. A job still running at the deadline answers
    `still_running`, and the caller reads back.
  - F1: `update()`, the pipe thread and every callback hold the bridge through one atomic
    `shared_ptr` load, kept in static storage that outlives `deleteInstance`. The last holder frees
    it, and the destructor never joins, blocks or calls the SDK. `stop()`, on the Disconnect thread,
    still releases the host suites, after the pipe thread is joined and before the slot is cleared.
    A verb that never returns leaks the bridge rather than freeing it under that verb. `shutdown()`
    clears the static slot before the DLL unloads.
- [ ] **Visible result:** none in normal use. A hung verb no longer hangs Premiere's Disconnect.
- [ ] **Unit:** synthetic-host cases for each model path:
  - a verb that blocks past its deadline: the client gets `still_running`, and `Disconnect` returns;
  - `Disconnect` on another thread while `Update` runs a slow verb: no access after free. The fake
    host poisons freed memory, and the check runs under AddressSanitizer if the MSVC build allows it.

  Trunk baseline: both cases hang or fault, checked by running them against v0.1 first. Failing
  number: any hang over 2 s or any fault. The TLA+ mutants `JNoDeadlineAgain` and `JFreeWithRefs`
  must still break.
- [ ] **Live:** install with the receipt (the operator approves). Re-prove 5 routed ids. Then
  disable and re-enable the surface in Preferences 5 times during playback: Premiere stays up, and
  the lifecycle log shows 5 disconnects and 5 connects.
- [ ] **Perf:** time spent inside `tick()` with an empty queue, p95 over 1,000 ticks. Not measured
  on trunk: measure it there first (the tick interval itself is Premiere's timer and moves by about
  1 ms, so it cannot show a cost this small). Failing number: more than 10 µs above trunk.

## B1. Typed native registry and per-id proof gate

- [ ] **Depends on:** trunk.
- [ ] **Files:** `cutdeck/native_registry.py` (new), `cutdeck/native_routes.py`,
  `docs/research/native-proofs.json` (new), `tools/premiere/ledger.py` (reads proofs and stops carrying them
  over), `tests/test_native_registry.py` (new), `tests/test_cutdeck_native_commands.py`.
- [ ] **One change:** `PROVEN` and `MENU` become one table of `CommandSpec`. Proofs live in
  `native-proofs.json`, and `prove-native` (B3) is their only writer. `command_for` returns a `Route`
  only for a spec with a proof whose effect is SAME_AS_MENU or EFFECT_READ on the running table hash.
  The types are in [design/protocol-architect.md](design/protocol-architect.md) section 3. Proofs sit
  in their own file and not in the ledger because the ledger is a generated 1.25 MB file that
  `ledger.py` reads, changes and writes back. A second writer would share that state.
  Import, all with `foreground: unasserted` and `table_hash: null` (the source runs checked neither,
  and stamping today's hash would claim a measurement nobody made). Every imported proof records
  `panel: timeline`, because every gap-probe case ran with focus null straight after
  `open_sequence` (90 of 90 replies show `focus: None`). `ExecuteCommand` acts on the focused panel,
  so `command_for` routes an id only when it can put that panel in focus first; otherwise it refuses.
  Until B4, that means `open_sequence` before every native call.
  - 58 SAME-AS-MENU and 2 SAME-AS-MENU UNDO-INCOMPLETE rows from the gap probe's
    `native_replay.json`, counted on 2026-12-03 (60 of the 62 routed ids);
  - `addvideotrack` and `deletetracks.empty` from `native_extra_part1.json`, because
    `cutdeck/commands/native.py` already calls them;
  - `cmd.edit.copy` from run `20261203-122500-bridge-copy`, which told the routes apart through a
    paste.

  `cmd.edit.undo` leaves routing. Until B2 it runs on the menu route. That gives 63 routed ids.
- [ ] **Visible result:** `python pp.py help native_command` lists each routed id with its proof run,
  date and panel. Deleting one proof row sends that id back to the menu route.
- [ ] **Unit:** `test_native_registry.py` fails when a routed id has no proof, or when a proof's
  effect is not one that routes. Mutation check: delete one proof and the test fails. Trunk baseline
  (`evidence/guardrail_baselines.py`, gate 1): **62 of 62 routed ids have no proof record.** Passing
  number: 0 of 63. This number is bookkeeping: it proves every routed id points at a recorded run,
  not that the run checked the foreground or the build. B3 is what makes the proofs strong.
- [ ] **Live:** on a scratch copy, `menu_command "Sequence > Add Edit"` with focus null replies
  `route: native`, and `read_timeline` shows the cut.
- [ ] **Perf:** none. It is a dict lookup.

## B2. One deny file for every route; Undo by receipt only

- [ ] **Depends on:** B1.
- [ ] **Files:** `cutdeck/deny.json` (new), `cutdeck/menu.py`, `cutdeck/keys.py`, `tools/premiere/ledger.py`,
  `cutdeck/native_bridge.py`, `cutdeck/commands/native.py`, `cutdeck/native_routes.py`,
  `tests/test_deny.py` (new), `tests/fixtures/premiere-27.0-commands.json` (copied from
  `evidence/command-table-27.0.0.88.json`).
- [ ] **One change:** one data file holds every deny class, and `menu.BLOCKED`, `keys.BLOCKED`,
  `ledger.py`'s rules and the plugin's `neverRun` (B5) all load it. Each class carries `name`,
  `reason`, `routes` and match fields (ids, id prefixes, id substrings, name suffixes, menu
  prefixes). It holds no regex, so B5 can generate a C++ header from it. The `routes` field exists
  because the lists disagree today. The classes:
  - dialog: a name ending "..."; also bare-id names that open a dialog (`cmd.edit.preferences.*`,
    `managepresets`, `settingsviewer`);
  - project lifecycle: open, close, `wingtip.closeproject`, new, import, export, revert, quit;
  - save: `cmd.file.save*`, `saveallprojects`, `wingtip.saveproject`;
  - history and undo: `cmd.history.*`, `cmd.edit.undo`, `cmd.edit.redo`, on the native route only.
    The menu and key routes keep Edit > Undo: `dialog.py`, `driver_commands.py`, `multicam.py`,
    `premiere_ui.py` and `commands/native.py` tell agents to recover with it;
  - long-running inside `Update()`: `cmd.sequence.preview*`, `renderandreplace`,
    `cmd.track.bidirectional`, `.forward`, `.backward`;
  - AI or credit-spending: every id the ledger's `AI_RULE` matches (assistant, generative, Enhance
    Speech and Audio, translation, credit, Firefly and more), plus `25rangeselection`,
    `generatecaptions`, `transcribeasset`, `18smartselection`, `add.to.mask.or.selection`,
    `subtract.from.mask.or.selection`, and `cmd.color.autotone` until it is shown to be local;
  - the ledger's user rules (`USER_RULE_NAME`, `USER_RULE_PATH`): export, quit, close, open,
    save-as, revert, import;
  - destructive cleanup: `removeunused`, `consolidateduplicates`, `workspace.delete`,
    `deletevideopreviews`, `deleteworkareavideopreviews`, `aeify`.

  The deny list is a floor. The allow side is B1's registry: `native_command` refuses an id outside it
  with class `unregistered`, except under B3's `ProofSession` on a scratch copy. That refuses the
  bare-id dialogs no name rule can find. It also cuts off the 37 ids that the helper log shows sent
  through free-form `native_command` and that no proof covers (mostly the gap probe's). The PR lists
  them; B9 proves the ones worth keeping. Native Undo runs only as `native_undo(receipt)`, where the receipt
  comes from a native write whose read-back showed a change while one project was open.
- [ ] **Visible result:** `pp.py native_command command=cmd.file.save` replies `denied` with class
  `save`. An id outside the registry replies `denied` with class `unregistered`. `pp.py native_undo`
  with a receipt from `add_video_track` restores the track count.
- [ ] **Unit:**
  - every must-deny id in the fixture is refused on every route its class names;
  - no registry id is denied;
  - menu Edit > Undo still runs;
  - `menu.BLOCKED` and `keys.BLOCKED` give the same sets as before, except where `deny.json` widens
    them on purpose, and each widening is listed in the PR.

  Trunk baseline (`evidence/guardrail_baselines.py`, gate 2): **45 of 108 must-deny ids pass the v0.1
  rule.** The must-deny set is the union of the ledger's own refusal rules and a regex written for
  this plan, so the gate cannot pass merely by agreeing with `deny.json`. Passing number: 0.
- [ ] **Live:** on a scratch copy:
  - `native_command cmd.file.save` replies `denied`, and the `.prproj` modified time does not change.
  - **(OK)** `add_video_track`, then `native_undo` with its receipt: the track count returns.
    `native_undo` with no receipt is refused.
- [ ] **Perf:** none. It is one lookup before the pipe.

## B3. `cdv.py prove-native`: one rerunnable proof per command

- [ ] **Depends on:** B1, B2.
- [ ] **Files:** `.claude/skills/verify-cutdeck/scripts/cdv.py`,
  `.claude/skills/verify-cutdeck/SKILL.md`, `cutdeck/win_input.py` (a foreground and last-input
  bracket), `cutdeck/native_registry.py` (`ProofSession`), `docs/research/native-proofs.json`,
  `docs/PREMIERE_FACTS.md`.
- [ ] **One change:** `cdv.py prove-native <id>...` mints a `ProofSession` after its scratch checks and
  runs these steps for each id:
  1. Check that only the run's copy is open, and that the live helper's command log shows no other
     caller in the last 30 min.
  2. Run `open_sequence` and the spec's focus.
  3. Read the state that the spec's `readback` names: a `read_timeline` field, a `prproj_reader` field
     after a save, a `read_frame` diff, a menu check mark, or a mixer or Lumetri get.
  4. Record the foreground HWND and `GetLastInputInfo`.
  5. Send `cmd.run`.
  6. Read back until the change shows or 2 s pass.
  7. Check the foreground and the last-input time. If either changed while the user was active, the
     verdict is INCONCLUSIVE, not FAIL.
  8. Write the `Proof` to `native-proofs.json` (its only writer) and regenerate the PREMIERE_FACTS
     "Native proofs" table from it.

  It sends Undo only through `native_undo(receipt)`, and only after the operator's OK. The gap probe's
  `native_replay.py` logic (gitignored today) moves here.
- [ ] **Visible result:** `cdv.py prove-native cmd.timeline.nudge.right.one` prints PASS with the
  before and after read, and writes one proof with `foreground: kept`.
- [ ] **Unit:** fake-Premiere tests cover each verdict: PASS, FAIL (no change), INCONCLUSIVE (input
  inside the window), REFUSED (denied id, a second project open, another caller in the log).
- [ ] **Live:** prove `cmd.timeline.nudge.right.one` from nothing, and re-prove 5 imported ids, one
  per read-back kind. The other 58 re-proofs are B3b.
- [ ] **Perf:** median wall time per id. Not measured on trunk: the gap probe logged dispatch time
  (`seconds`, 0.011 s for Add Edit) but not time per case. Measure it from `native_replay.log`
  timestamps before building. Failing number: a median above 30 s per id.

## B3b. Re-prove the imported ids

- [ ] **Depends on:** B3.
- [ ] **Files:** `docs/research/native-proofs.json`, `docs/PREMIERE_FACTS.md` (regenerated).
- [ ] **One change:** run `prove-native` over the 58 imported ids B3 did not re-prove. A verdict
  that matches its import turns `foreground: unasserted` into `kept` and stamps the table hash. A
  mismatch is a finding and drops the id from routing.
- [ ] **Visible result:** `pp.py help native_command` shows no `unasserted` proof.
- [ ] **Unit:** the B1 gate tightens to `foreground: kept` and a non-null table hash.
- [ ] **Live:** the run itself, one queue on one scratch copy.
- [ ] **Perf:** total run time. Failing number: a median above B3's 30 s per id.

## B5. Plugin v0.2 dispatch: cached index, generated deny list, table hash, overlap counter

- [ ] **Depends on:** S1, B2 (it generates its deny header from `cutdeck/deny.json`).
- [ ] **Files:** `tools/native-cutdeck/CutDeckBridge.cpp`, `tools/native-cutdeck/build.ps1`
  (generates `DenyList.h`), `tools/native-cutdeck/ProbeHost.cpp`, `tools/native-cutdeck/README.md`,
  `tests/test_native_bridge.py`.
- [ ] **One change:**
  - `cmd.run` looks up `(context, command)` in a hash index. The index is built once per connect and
    rebuilt on a miss before the plugin answers `not_found`.
  - The plugin computes the command-table hash when it builds the index and reports it in
    `host.info`. A request carrying `expect_table` is refused with `build_mismatch` when the hashes
    differ.
  - The deny check uses the generated header in place of `neverRun`'s word rule.
  - `tick()` counts the ticks in flight at entry and keeps the maximum, and `host.info` reports it as
    `maxConcurrentTicks`. Probe d left this open, and B10 needs the answer.
- [ ] **Visible result:** `native_command` replies as before. `host.info` shows `version 0.2.0`, the
  table hash and `maxConcurrentTicks`.
- [ ] **Unit:**
  - the harness and the Python evaluator refuse the same set over the 1,486-row fixture;
  - a miss rebuilds the index;
  - `expect_table` mismatch is refused;
  - a synthetic host that calls `Update` from two threads raises `maxConcurrentTicks` to 2;
  - all 21 existing checks pass.
- [ ] **Live:** install with the receipt (the operator approves the reinstall). Re-prove 5 routed ids
  with `prove-native`. Read `maxConcurrentTicks` after 60 s of playback and after 60 s idle. If it is
  above 1, B10's fence assumes overlapping ticks.
- [ ] **Perf:** time inside the tick for one `cmd.run`, p95 over 100 calls with a fixed id mix (ids
  near the start, middle and end of the table, plus misses). Trunk has only two single samples
  (probe c: 2.0 ms for `addvideotrack`, 5.3 ms for a miss), so measure the same mix on trunk first. Target: p95 under 0.2 ms over 100 calls. Failing
  number: p95 at or above 0.5 ms.

## B7. ColorGrade verbs

- [ ] **Depends on:** B3, B5.
- [ ] **Files:** `tools/native-cutdeck/CutDeckBridge.cpp`, `ProbeHost.cpp` (a fake ColorGrade
  suite), `README.md`, `cutdeck/commands/native.py` (`native_colorgrade`), `docs/PREMIERE_FACTS.md`.
- [ ] **One change:** register `ControlSurfaceSuite` 3 and the plugin ColorGrade suite, as the probe
  build did, so the host hands out a real ColorGrade ref. Add the verbs `colorgrade.list` (operation,
  module), `colorgrade.get`, `colorgrade.set {to}`, `colorgrade.reset` and `colorgrade.bypass`. The SDK
  only takes deltas, so `set {to}` reads the value in the same op and applies the difference, and
  sending it twice changes nothing. A write is read back on a later tick.
- [ ] **Visible result:** `pp.py native_colorgrade` lists the 19 Adjust parameters.
- [ ] **Unit:** a harness check for each verb against the fake suite, plus the error path (no active
  operation gives kSPBadParameterError).
- [ ] **Live:** on a scratch clip, `prove-native cmd.colortools.addadjustoperation`, then
  `colorgrade.list` shows an active Adjust operation. Then:
  1. `get` Exposure.
  2. `set {to: start + 0.5}`, and read it on the next tick and through `read_timeline
     effects=params`.
  3. `set {to: start}` and read back the starting value exactly.

  This is the first value read or written on a graded clip. If it fails, the verbs ship read-only and
  the write stays unproven.
- [ ] **Perf:** a one-parameter write, from request to the confirmed value. Trunk has no ColorGrade
  route, so the baseline is the Lumetri equivalent (`lumetri.set` delta plus a get on the next tick).
  It is not measured yet: measure it on trunk first. Expected about 2 ticks (inferred from the 10.35 ms
  tick). Failing number: a median above 25 ms.

## B10. Event stream on a second pipe

- [ ] **Depends on:** B5 (its `maxConcurrentTicks` number), and the TLA+ model in
  [design/events-tla.md](design/events-tla.md) passing with the chosen fence.
- [ ] **Files:** `tools/native-cutdeck/CutDeckBridge.cpp`, `ProbeHost.cpp`, `README.md`,
  `cutdeck/native_bridge.py` (`events()`), `cutdeck/helper` fan-out over ws:7891, `tests/test_native_bridge.py`.
- [ ] **One change:** the merged design in [design/events-judge.md](design/events-judge.md). The
  cross-judge chose arena-1, 23 to 17.
  - **Pipe:** `\\.\pipe\CutDeckNativeEvents`, duplex and overlapped, one instance, remote clients
    rejected, 64 KB buffer. One read always stays pending, so a dead client frees the pipe even when
    Premiere is idle.
  - **Ring:** a static lock-free queue (many writers, one reader) of 1024 slots of 64 bytes. Every
    callback, on any thread, only copies its arguments into a slot and signals a static event. It does
    not allocate, lock or log.
  - **Overflow:** drop the newest event and count it. Adjacent `transport.time` events in one drain
    merge into the last. Nothing else merges.
  - **Gaps:** the sender stamps `seq` after merging, as `seq += 1 + dropped`, so a jump means real loss.
    `epoch` changes when the plugin restarts.
  - **No client:** the sender still drains, keeps a transport cache, and advances `seq`.
  - **Reconnect:** a new client gets `hello` (epoch, seq, cached transport state, Lumetri mode), then
    live events. Nothing is replayed. The client re-reads mixer and Lumetri through the command pipe
    after `hello`, after a gap, and after `lumetri.changed`. The mixer stays out of the cache because
    the plugin's own mixer writes fire no callback (probe d).
  - **Slow client:** a write pending for more than 2 s is cancelled and the client disconnected.
  - **Teardown:** the whole callback, string copy included, sits inside an in-flight count, with
    sequentially consistent atomics. `stop()` clears `accepting`, waits at most 1 s for the count to
    reach 0, cancels the I/O, joins the sender, then releases the host suites. If the wait times out,
    `shutdown()` keeps the string suite instead of releasing it. `start()` sets `accepting` only once
    the sender runs.
  - The one SDK call outside `Update()` is `CopyToUTF8String` in `SetTimeDisplay`, because the string
    lives only for the call. Probe d made that call live from pool threads. The README rule changes to
    say so.
- [ ] **Visible result:** `pp.py native_events seconds=5` prints transport, mixer and Lumetri events
  while the user plays and mutes in Premiere.
- [ ] **Unit:** in the synthetic host:
  - 9 threads fire `SetTimeDisplay` while the host thread fires state edges: `seq` is contiguous, the
    order within each thread is kept, and every edge arrives;
  - no client; a client that never reads (kicked at 2 s, its reconnect gets `hello`); a flood past
    1024 (the `seq` jump equals the drop count); a second client gets `busy`;
  - `Disconnect`, `DeletePluginInstance` and `Shutdown` while the 9 threads fire and a write is
    pending: joined within 1 s, and no string-suite call after release;
  - callback p99 under 20 µs.
- [ ] **Live:** on a scratch copy:
  - play 10 s: the time-event count matches probe d's rate, and `seq` is contiguous;
  - mute with the Audio Track Mixer button gives a `mixer.state` event;
  - a Lumetri change gives `lumetri.changed`;
  - a client that stops reading during playback leaves the tick near its p95 (11.3 ms) and is
    kicked;
  - quitting Premiere with a stalled client exits cleanly, and the lifecycle log shows `disconnect`.
- [ ] **Perf:** two numbers.
  - Callback cost inside Premiere's threads. Trunk baseline: the v0.1 callbacks do nothing, and probe
    d's recorder (a mutex and a deque) was not timed. Failing number: p99 above 20 µs in the harness.
  - Idle tick p50 with a client connected during playback. Trunk baseline: 10.35 ms (probe c).
    Failing number: more than 0.5 ms above it.

## B4. Background panel focus for the native route

- [ ] **Depends on:** B3.
- [ ] **Files:** `cutdeck/keys.py`, `cutdeck/native_routes.py`, `cutdeck/native_registry.py`,
  `tests/test_cutdeck_keys.py`, `tests/fakes/premiere_input.py`, `docs/PREMIERE_FACTS.md`.
- [ ] **One change:** when a command takes the native route, `run_focused` sets focus without
  touching the foreground.
  - The timeline is focused by `open_sequence`, with no `_bring_to_front` after it, and the active
    sequence is read back.
  - Any other panel is focused by Bridge `cmd.run global uif.window.<Panel>`, using the bare id.
  - The registry holds each panel's focus id as a proved spec, and the 4 forms that misbehaved stay
    out: bare `Timelines` sent to a focused timeline, `Timelines.0.0`, `Program Monitors.0.0` and
    `Color Controls.0.0`.
  - The key route keeps its foreground path.
- [ ] **Visible result:** `native_command command=cmd.sequence.razorateditline.all focus=timeline`
  cuts while another app stays in front.
- [ ] **Unit:** the fake counts foreground calls: 0 on the native route, 1 on the key route. The
  timeline is never focused with the bare Timelines id.
- [ ] **Live:** probe b2's scenario as a `prove-native` case. With another app in front, focus
  Program, Timelines, Effect Controls, then Timelines, and run Add Edit to All Tracks after each. It
  must cut only after Timelines, and the foreground must stay the same at every step.
- [ ] **Perf:** foreground changes per `native_command focus=timeline`, counted by the `win_input`
  bracket. Trunk baseline: 1, read from the code (`keys.run_focused` calls `_bring_to_front` after
  `open_sequence`). Measure it
  live before building. Failing number: any value above 0.

## B6. `batch` verb and `to` setters

- [ ] **Depends on:** C1, B5.
- [ ] **Files:** `tools/native-cutdeck/Json.h` (arrays of flat objects), `CutDeckBridge.cpp`,
  `ProbeHost.cpp`, `README.md`, `cutdeck/native_bridge.py` (`batch()`), `cutdeck/commands/native.py`,
  `tests/test_native_bridge.py`.
- [ ] **One change:** the batch protocol in
  [design/protocol-architect.md](design/protocol-architect.md) section 1.
  - It is additive. A v0.1 single line stays valid.
  - Ops run in order inside one `Update()`. Every op is checked before the first runs: verb, args,
    lookup, deny, `expect_table`. After that, only `sdk_error` and `budget` can leave the batch partly
    applied.
  - It is documented as **not atomic**. The reply has one entry per op: `ok`, `error` or `not_run`
    (`stopped` or `budget`).
  - Refused before anything runs: a nested batch, more than 64 ops, a read after a write (a read in
    the same tick is stale), and two writes to the same target.
  - The in-tick budget defaults to 4 ms and is capped at 8 ms. The first op always runs.
  - `lumetri.set` and `mixer.set` gain a `{to}` form that converges, like B7's.
  - `cmd.run` inside a batch is allowed only for ids whose proof has `batched: true`.
  - The read-back goes in the next request. The reply's `tick.seq` shows it ran later.
- [ ] **Visible result:** `pp.py native_lumetri` takes several parameters in one call.
- [ ] **Unit:** the harness repeats probe c's cases (op k fails with and without stop, budget stop),
  plus a bad id at op k that runs 0 ops, each parse refusal, and a v0.1 plugin refusing `ops`, which
  the client answers by sending the ops as single lines.
- [ ] **Live:** probe c's fader batch (4 channels, a bad channel in the middle) and 15 Lumetri `to`
  writes, read back exactly on the next request and restored. Sending the same batch twice leaves the
  values unchanged.
- [ ] **Perf:** 15 Lumetri writes, from request to reply. Trunk baseline: 15 single Lumetri calls, not
  yet measured (probe c measured 156.6 ms for 15 single no-ops, so about 15 ticks is expected).
  Measure it on trunk first. Target: one batch at or under 15 ms (probe c: 11.8 ms). Failing number:
  above 25 ms.

## B8. `multicam_cut` on the Bridge

- [ ] **Depends on:** B3, B4.
- [ ] **Files:** `cutdeck/multicam.py`, `cutdeck/native_registry.py`,
  `tests/test_cutdeck_multicam.py`, `docs/PREMIERE_FACTS.md`.
- [ ] **One change:** the angle switch uses `cmd.multicam.choosenocut.camera<N>` through the Bridge
  after `select_clips` and timeline focus (B4), and no longer goes through the menu. An `IsMulticam`
  check read from a save replaces the `menu.items()` scan. `multicam_cut` takes camera names, and
  matches them against menu paths today. The new path maps each name to its track index from the
  saved multicam source, because `choosenocut.camera<N>` takes an index. The save loop stays as the
  read-back.
- [ ] **Visible result:** `multicam_cut` runs with another app in front.
- [ ] **Unit:** the fake shows 0 foreground calls and the same cut list as before.
- [ ] **Live:** first `prove-native` the multicam batch: `choosenocut.camera1` and `.camera2`,
  `choose.camera.2`, `next.camera`, `previous.camera`, `cmd.clip.multicam.toggle`. Then repeat the
  2026-12-03 run 20261203-131817 cut list on a scratch copy. The saved `camera` per segment must
  equal that run's.
- [ ] **Perf:** two numbers, both measured on trunk's `multicam_cut` before building.
  - Foreground grabs per angle switch. Trunk: about 2, read from the code (`multicam.py:92-148`), not
    yet measured. Failing number: above 0.
  - Wall time per cut. Trunk: not yet measured. Failing number: slower than trunk's median.

## B9a-c. Family proof batches

Each family is registry rows plus their read-back adapters, proved with `prove-native` one id at a
time. The code is written in parallel worktrees, one family each, and the live proofs run in one
queue. The lists come from the four family readers in this run. Their reports are in the session
scratchpad and summarised in `decisions.tsv`.

- [ ] **B9a timeline** (depends on B3): `addvideotrack` and `deletetracks.empty` (re-proved with the
  foreground asserted), `nudge.right.one`, `nudge.up`, `rippletrimpreviousedittoplayhead`,
  `tlnav.select.clip.at.playhead`, `tlnav.select.next.clip`, `timeline.paste.to.same.track`,
  `edit.label.7` (read after a save), and `togglelockvideotracks` (read after a save, then toggled
  back). `read_timeline` has no lock, label or targeting field, so these three read a saved copy.
- [ ] **B9b color** (depends on B3 and B7): `togglelumetribypass`, `resettone`,
  `clipgrid.pastegradetoclip.andreplace`, `edit.clipgrid.pastegradetoclip`, `addadjustoperation`,
  `resetoperation`, `set.colorgrade.marker` and `invert.mask`.
- [ ] **B9c audio and QC** (depends on B3): the four `nudgevolume*` ids, read through the Volume
  Level in `read_timeline effects=params`, plus `togglesafearea` and `output.composite`, read through
  the menu check mark. `cmd.monitor.rulers` and `cmd.monitor.guides` are left out: the ledger refuses
  them by rule as preference changes. Open question: do monitor toggles act without Program Monitor
  focus?

For each family:
- **Unit:** the B1 gate passes on the new rows.
- **Live:** one `prove-native` PASS per id. An id that fails stays out with its FAIL proof.
- **Perf:** one number, the median `prove-native` wall time per id from B3. Failing number: above
  B3's 30 s.

## B11. Mixer components, meters and automation

- [ ] **Depends on:** B6, B10.
- [ ] **Files:** `tools/native-cutdeck/CutDeckBridge.cpp`, `ProbeHost.cpp`, `README.md`,
  `cutdeck/commands/native.py` (`native_mixer` gains the new verbs), `tests/test_native_bridge.py`.
- [ ] **One change:** verbs for the mixer calls the header offers and v0.1 leaves out:
  `HasComponent`, `GetComponentName`, component parameter get, `set {to}` and bypass,
  `GetChannelMeterValues`, and `GetAutomationMode` and `SetAutomationMode`. Meters reach the client as
  B10 events at a fixed rate, not as polled calls.
- [ ] **Visible result:** `pp.py native_mixer verb=components channel=1` lists a track's inserts.
- [ ] **Unit:** harness checks for each verb against the fake mixer suite, with the error paths.
- [ ] **Live:** on a scratch copy with one Parametric EQ on a track, list the inserts, set one band
  with `{to}`, and read it back on the next request. Collect meters during 5 s of playback.
- [ ] **Perf:** meter events per second delivered. Trunk baseline: 0, since v0.1 has no meter verb.
  Failing number: below 10 per second.

## B12. `Navigate` and the rest of the transport actions

- [ ] **Depends on:** B3, B5.
- [ ] **Files:** `tools/native-cutdeck/CutDeckBridge.cpp`, `ProbeHost.cpp`, `README.md`,
  `cutdeck/commands/native.py` (`native_transport`), `cutdeck/native_registry.py`.
- [ ] **One change:** expose the transport suite's `Navigate`, then prove `pause`, `goto_next`,
  `goto_previous` and the shuttle actions with `prove-native`. The read-back is `transport.get` plus
  the UXP playhead.
- [ ] **Visible result:** `pp.py native_transport action=goto_next` moves the playhead to the next
  edit with Premiere in the background.
- [ ] **Unit:** a harness check for each action against the fake transport suite.
- [ ] **Live:** one `prove-native` PASS per action on a scratch copy.
- [ ] **Perf:** none. Each action is one tick, as the other transport verbs already are.

---

## Cut or deferred, and why

- **Phase 4 flagship workflows become follow-up issues.** The auto colour grader, auto mixer, motion
  polish and zero-export QC gate are products. Each depends on B6, B7, B10 or B11, and each needs its
  own success measure: a grade match score, loudness targets, the user's own corrections. They do not
  belong in a transport epic. Proposed issues:
  1. Shot matcher on Transmit plus ColorGrade (after B7).
  2. Mix assistant on meters and automation (after B11).
  3. Visual QC gate on monitor toggles plus `read_frame` (after B9c).
  4. Workflow observer #131 on the event stream (after B10).
- **Persistent command connection: kept out.** At most one job is live at a time, because `answer()`
  blocks for each line. That keeps the SDK calls serial while tick overlap is unproven, and it lets a
  batch's leading reads see every earlier write. A held connection on the one pipe instance would
  also shut out other sessions. The open cost hides inside the tick wait: 50 single calls took 520 ms,
  which is 50 ticks. Two numbers would reopen it, and only once B5 shows `maxConcurrentTicks` is 1:
  more than 1% of write-then-read pairs needing a second read tick, or `busy` wait p95 above one tick
  with several helper sessions running. See [design/protocol-architect.md](design/protocol-architect.md)
  section 2.
- **Client op ids for deduplication: not adopted.** A reply of `ok` means dispatched, not done, so a
  dedup table would give false confidence. The setters converge instead (`set {to}`), and recovery
  always reads back.
- **Keyframe interpolation setters** (`cmd.effectcontrols.interpolation.*`). There is no proven way to
  select a keyframe. Only `cmd.timeline.interpolation.delete` is a candidate, for a later B9 batch.
- **Mask tracking, rendering, generative tools, history steps.** Denied in B2. Mask tracking would
  need an asynchronous job with cancel, never run inside `Update()`, and that would be its own issue.
- **Marker suite.** It does not see sequence markers on 27.0. Markers stay on UXP.
- **`breakouttomono`, `audiocategorization`, `graphicsinspector.*`, `titler.*` and the
  `cmd.audiomixer.*` toggles.** Denied until a read-back exists.

## What stays unproven

- Whether two `Update()` calls overlap. B5 measures it, and B10's fence assumes they can until then.
- Whether Premiere calls Disconnect during an `Update()` or a callback. S1 and B10 guard against it
  without knowing.
- The TLA+ paths in S1 are from a model and code reading. They were not reproduced live, and S1's
  unit box reproduces them in the synthetic host first.
- The event-ring model checks a design with a lock, not the merged lock-free one. B10 re-models it
  before any C++.
- ColorGrade values on a graded clip (B7's live box).
- How many undo steps one batch makes. Measuring it needs Undo, which needs the operator's OK.
- Whether `open_sequence` sends input. It changed `GetLastInputInfo` in probe b2, but not the
  foreground.
- Whether monitor toggles act without Program Monitor focus (B9c).
- Whether `ParameterValueChanged`, ColorGrade, `AppModeChanged` and marker callbacks ever fire on
  27.0.
- What a long-running command does inside `Update()`. It is denied, not tested.
- No imported proof asserted the foreground or the build. B3 and B3b re-prove all 63 with both
  checks.
- Whether routed commands that act on a panel other than the timeline behave the same when that
  panel has focus. Every proof so far ran with the timeline focused.
