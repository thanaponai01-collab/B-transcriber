# CutDeck Bridge epic (#324): plan

Goal: agents drive more of Premiere in the background through CutDeck Bridge. Each action costs
about one host tick (10 ms), takes no foreground and no input, and the routing table holds no
command without its own live proof.

This file is the plan. It builds no feature. The evidence behind each claim is in
[evidence/](evidence/). The measured facts are in [grounding.md](grounding.md), the design notes
are in [design/](design/), and the decision log is [decisions.tsv](decisions.tsv). The probe code
is in [probe/](probe/). The probe code is throwaway and never merges as product code.

Where this file and a design note disagree, this file wins. The notes record each design step as it
was taken, and the interrogation rounds changed several of their choices afterwards. For example,
the tick-overlap counter moved from B5 to S1.

## What changes

- **A retried command can run twice today. C1 fixes that first.** This code path was read from the
  source and not reproduced live. When the pipe closes before a reply, `native_bridge.py:54` raises
  `unavailable`. `native_routes.py:149` treats `unavailable` as "the Bridge got no request", so it
  sends the same command again through the menu route. The first copy may already have run.
- **Commands move into a typed registry with proof status.** Today routing reads a dict of 62 ids,
  and none of them has a proof record (gate 1: 62 of 62 fail). B1 imports the 2026-12-03 gap-probe
  verdicts as proofs marked `foreground: unasserted`. B3 and B3b then re-prove each id with the
  foreground asserted.
- **One deny file serves every route.** Today `menu.py`, `keys.py`, `ledger.py` and the plugin's
  `neverRun` each hold their own deny list. The lists disagree. The menu route allows File > Save,
  and the key route denies it. 45 of 108 must-deny ids pass `neverRun` (gate 2). Among them are
  Save, Close Project, Clear History, Undo, the render commands, mask tracking, Generative Extend,
  Enhance Speech and caption translation. Native Undo leaves the routing table. It runs only
  against a receipt from a confirmed change. The menu's Edit > Undo keeps working, and a dozen
  command replies name it as the way back.
- **One harness proves each command and writes the proof.** A new route costs one harness run, not
  a hand-built probe.
- **Panel focus stops taking the foreground.** `uif.window.<Panel>` sent through the Bridge moves
  Premiere's focus while Premiere stays in the background (probe b).
- **The plugin reaches v0.2.** It caches the command table and adds a `batch` verb that is not
  atomic (probe c). It also adds ColorGrade verbs (probe a) and pushes events on a second pipe
  (probe d and the arena).

**How this run read step 3 of the brief ("build the lever").** The two guardrail gates exist now as
a measuring script, `evidence/guardrail_baselines.py`, and the 27.0 command-table fixture beside
it. The script prints the failing numbers on trunk. The gates become tests in B1 and B2, and the
proof harness is B3. This run did not add the gates to `tests/`. A test that fails on trunk would
break CI, and the brief asked for a plan, not features.

## Probe results (2026-12-03, Premiere 27.0.0.88, scratch copy `copy-20261203-134306`)

| Probe | Verdict | What was observed | Evidence |
|---|---|---|---|
| a. Suite3 and ColorGrade | VERIFIED for reads | A test build that registers `ControlSurfaceSuite` 3 loads beside v0.1. The host gave a ColorGrade ref (error 0). The Adjust operation lists 19 float parameters. One is `ColorGrade.ColorContrast.Contrast`, with range 0 to 2, default 1 and step 0.01. On an ungraded clip the active operation is Unknown, and the zone reads fail with kSPBadParameterError. No value was read or written on a graded clip. | `evidence/probe_a.json`, `evidence/probe-lifecycle-5116.jsonl` |
| b. Panel focus | VERIFIED, the `uif.window` family works except four forms | With Premiere in the background, `cmd.run global uif.window.<Panel>` moved Premiere's focused HWND in 4 to 14 ms. The OS foreground window did not change in 10 of 11 calls. The eleventh call was inconclusive, because the foreground moved while the user was typing. Add Edit to All Tracks cut only after Timelines focus: Program 1 to 1, Timelines 1 to 2, Effect Controls 2 to 2, Timelines 2 to 3. The probe also found problems. The bare `uif.window.Timelines` switched to the next sequence when a timeline already had focus. `Timelines.0.0` and `Program Monitors.0.0` did not move focus. `Color Controls.0.0` opened a floating panel window. `open_sequence` changed `GetLastInputInfo`. | `evidence/probe_b2.json`, `evidence/probe_b.json` |
| c. Batch | VERIFIED, and **not atomic** | 50 no-op verbs took 15.6 ms in one tick, against 520 ms as single calls. 15 Lumetri deltas took 11.8 ms, and the inverse batch restored all 15 exactly. When verb k fails at the host (sdk_error 1348563565), the verbs before it stay applied. With stop-on-error, 3 of 4 faders stayed changed. A read in the same tick does not see a mixer write, but a read on the next tick does. `cmd.run` spends 2 to 5 ms inside the tick on a scan of 1,486 rows. | `evidence/probe_c.json` |
| d. Callbacks | VERIFIED, with one open question | `Update()` runs on a thread pool, with 4 threads at idle and 12 in playback. Premiere's UI thread is 42984. `SetTimeDisplay` fired about once per frame from up to 9 threads. Play, stop and record state fired on the UI thread. So did mixer config and selection, and Lumetri `ModeChanged` and `AllChanged`. Mixer channel state, automation mode and component parameter fired on thread 16492. Plugin `Suspend` and `Resume` were also seen. These callbacks were not seen: `ParameterValueChanged`, ColorGrade callbacks, `AppModeChanged` and marker callbacks. The plugin's own mixer writes fire no callback. **Open question.** Do two `Update()` calls overlap? The smallest gap seen was 7.2 ms. | `evidence/probe_d.json`, `evidence/probe_d_threads.txt` |

The probe build passed all 21 synthetic-host checks of v0.1 before it went live
(`output/native-cutdeck-probe/harness-proof.txt`). It is installed beside v0.1 as
`CutDeckBridgeProbe.acsrf`, with a hash receipt. `probe/uninstall-probe.ps1` removes it.

### What the issue got wrong

- **"10.45 ms median per action".** That figure is 50 back-to-back no-op `host.info` calls, and each
  call waits one tick. The measured idle tick is p50 10.35 ms and p95 11.30 ms (953 samples). An
  action's *effect* still needs a read-back on a later tick. Nobody has measured that
  confirmed-effect latency yet. The 2 s in `commands/native.py` is a settle timeout, not a latency.
  B3 records the confirmed-effect latency for every proof. The plan measures dispatch and confirmed
  effect separately.
- **"23 already-observed gap-probe commands".** PREMIERE_FACTS:437 lists 21 working ids. 2 of them
  are already routed, and 2 were shelved because their state cannot be read back. The issue's list
  also names ids the probe never ran (`nudge.left`, `roughcut.add*audiotrack`,
  `joinallthroughedits`).
- **"Atomic batch".** Probe c shows that the batch is not atomic. The verb is named `batch` and
  documented as ordered and non-atomic.
- **"Last foreground dependency".** Since #325, `open_sequence` focuses the timeline, and it needs
  no foreground. `keys.run_focused` still calls `_bring_to_front` afterwards. Every other panel goes
  through the key route, which takes the foreground first. B4 removes both foreground steps for the
  native route.
- **"Suite3 upgrade".** In the 27.0 headers, `ControlSurfaceSuite1`, `2` and `3` are one struct. The
  change is a registration version and a real `GetColorGradeRef`, not a new layout.

## PR ids in landing order

| # | PR | Depends on | Risk it retires |
|---|---|---|---|
| B0 | This plan and the probe evidence (docs only) | trunk | the four premises |
| C1 | Client error taxonomy: `lost`, `busy` loop, read deadline | trunk | a command run twice; a hung client |
| S1 | Plugin lifetime fixes and the tick-overlap counter | C1 | Premiere freezing or crashing on Disconnect; the unknown B10 rests on |
| B1 | Typed native registry and per-id proof gate | trunk | unproven ids in the routing table |
| B2 | One deny file for every route; native Undo by receipt only | B1 | a denied class reaching any route |
| B3 | `cdv.py prove-native`: one rerunnable proof per command | B1, B2 | hand-built probes; proofs with no foreground check |
| B4 | Background panel focus for the native route | B3 | foreground theft, the goal's headline |
| B3b | Re-prove the 58 other imported ids with the foreground asserted | B3, B4 | the zero-theft claim resting on unchecked runs |
| B5 | Plugin v0.2 dispatch: cached index, generated deny list, table hash | S1, B2, B3 | 2 to 5 ms table scans inside the tick |
| B7 | ColorGrade verbs (Suite3 registration) | B3, B5 | values on a graded clip |
| B10 | Event stream on a second pipe | S1, B5 | polling; a callback crashing Premiere |
| B6 | `batch` verb and `to` setters | C1, B5 | 15 tweaks as 15 ticks |
| B8 | `multicam_cut` on the Bridge | B3, B4 | 2 foreground grabs per angle switch |
| B9a-c | Family proof batches: timeline (10), color (8), audio and QC (6) | B3; B9b also B4 and B7; B9c also B4 | routes nobody proved |
| B11 | Mixer components, meters and automation | B6, B10 | DSP control |
| B12 | `Navigate` and the rest of the transport actions | B3, B5 | small gaps |

The order puts the two bug fixes and the gates first (C1, S1, B1, B2, B3). S1 comes from the TLA+
model, which found a freeze and a use-after-free path in today's plugin. S1 also carries the
tick-overlap counter, so the first reinstall answers whether ticks overlap, the plugin unknown that
B10 depends on. B4 follows the harness at once. It is Python only, and it retires foreground theft,
the goal's main risk. The remaining live unknowns come next: dispatch cost (B5), graded-clip values
(B7) and callback concurrency inside Premiere (B10). Features that build only on proven work come
last.

```mermaid
graph LR
  trunk --> B0 & C1 & B1
  C1 --> S1
  B1 --> B2
  B1 & B2 --> B3
  B3 --> B4
  B3 & B4 --> B3b
  S1 & B2 & B3 --> B5
  B3 & B5 --> B7
  S1 & B5 --> B10
  C1 & B5 --> B6
  B3 & B4 --> B8
  B3 --> B9a
  B4 & B7 --> B9b
  B4 --> B9c
  B6 & B10 --> B11
  B3 & B5 --> B12
```

**Dependencies.** B0, C1 and B1 depend only on trunk. S1 waits only on C1's error code. B2 adds its
deny test on top of B1's registry. B6 needs C1's client fixes because its partial replies use
`lost`.

**Live work runs one PR at a time.** There is one Premiere. Code writing and reading run in
parallel. B9a to B9c are written in parallel worktrees, one family each, and proved one after
another on one scratch copy. Every plugin PR (S1, B5, B6, B7, B10, B11, B12) needs an admin
reinstall and a Premiere restart, and the operator approves each reinstall. Land them in the order
above so that each install carries one change.

**Operator approval inside live boxes.** A live box waits for the operator's OK before it sends
Undo or a history step, and before it sends any command while a second project is open. These
boxes are marked **(OK)**.

**Review-gated PRs.** Each of these PRs changes an interaction, so the operator reviews it before
merge: B2 (the menu route refuses more, and Undo moves behind a receipt), B4 (focus behaviour) and
B8 (`multicam_cut`).

---

## C1. Client error taxonomy

- [ ] **Depends on:** trunk.
- [ ] **Files:** `cutdeck/native_bridge.py`, `cutdeck/native_routes.py`,
  `tests/test_native_bridge.py`.
- [ ] **One change:** errors follow the table in
  [design/protocol-architect.md](design/protocol-architect.md) section 4.
  - A pipe that closes after the request was written raises `lost`, not `unavailable`. `lost` is not
    in `FALLBACK`, so the menu route never re-runs a command the Bridge may have run.
  - On `ERROR_PIPE_BUSY` from `CreateFile`, the client loops on `WaitNamedPipe` until the deadline
    and then raises `busy`. `busy` leaves `FALLBACK`, because the menu fallback takes the foreground
    and waiting is cheaper. `FALLBACK` keeps only `unavailable`, which means the pipe is absent.
  - The reply read has a deadline of `timeout_ms` plus 1 s. Today a running job can block the read
    with no limit.
- [ ] **Visible result:** a helper call whose pipe closes mid-reply reports `lost` and does not fall
  back to the menu.
- [ ] **Unit:** three cases against a Python fake pipe server, because the plugin's serve mode
  cannot misbehave on purpose:
  - A server that closes after reading the request gives `lost` and no menu call.
  - A server that never replies gives `lost` within the deadline.
  - A second client while one is connected gives `busy` after the loop.

  Trunk baseline: the first case gives `unavailable`, then a menu call. This is read from
  `native_bridge.py:54` and `native_routes.py:149`, and a test proves it before the fix. Failing
  number: any menu call after a written request.
- [ ] **Live:** none. The cases need a server that misbehaves on purpose, so the harness covers them.
- [ ] **Perf:** none.

## S1. Plugin lifetime fixes and the overlap counter

- [ ] **Depends on:** C1 (it maps `still_running` to C1's `lost`).
- [ ] **Files:** `tools/native-cutdeck/CutDeckBridge.cpp`, `tools/native-cutdeck/ProbeHost.cpp`,
  `tools/native-cutdeck/README.md`, `cutdeck/native_bridge.py` (maps `still_running` to `lost`).
- [ ] **One change:** the two fixes from [design/events-tla.md](design/events-tla.md).
  - F2: the pipe thread never waits without a deadline. Today the wait after a failed expire claim
    has neither a deadline nor a `stopping` check. A job still running at the deadline answers
    `still_running`, and the caller reads back.
  - F1: `update()`, the pipe thread and every callback hold the bridge through one atomic
    `shared_ptr` load. The pointer sits in static storage that outlives `deleteInstance`. The last
    holder frees the bridge, and the destructor never joins, blocks or calls the SDK. `stop()` still
    releases the host suites on the Disconnect thread. It does so after the pipe thread is joined
    and before the slot is cleared. A verb that never returns leaks the bridge instead of freeing it
    while that verb runs. `shutdown()` clears the static slot before the DLL unloads.
  - The overlap counter moves here from B5, so it ships in this reinstall. `tick()` counts the ticks
    in flight at entry and keeps the maximum, and `host.info` reports it as `maxConcurrentTicks`.
    B10 needs that number, and with this move B10 no longer waits behind B1 and B2.
  - Host fence (from the re-model of the merged design, [design/tla/merged-results.md](design/tla/merged-results.md)).
    The same in-flight count, kept with sequentially consistent atomics, guards the host suites.
    `tick()` returns at once when `stopping` is set. After the pipe join, `stop()` waits a bounded
    time for the count to reach 0, and only then releases the host suites. On timeout it skips
    `host.release()` and sets `fenceExpired`, so `shutdown()` keeps the string suite too. Without
    this fence the model breaks: F2 lets the pipe thread answer `still_running` while the command is
    still inside the host, and Disconnect then releases the suites under it (15 steps).
- [ ] **Visible result:** none in normal use. A hung verb no longer hangs Premiere's Disconnect.
- [ ] **Unit:** synthetic-host cases for each model path:
  - A verb that blocks past its deadline. The client gets `still_running`, and `Disconnect` returns.
  - `Disconnect` on another thread while `Update` runs a slow verb. No memory is accessed after it
    is freed. The fake host poisons freed memory, and the check runs under AddressSanitizer if the MSVC
    build allows it.

  Trunk baseline: both cases hang or fault. The PR checks this by running them against v0.1 first.
  Failing number: any hang over 2 s or any fault. The TLA+ mutants `JNoDeadlineAgain` and
  `JFreeWithRefs` must still break. A third case: `Disconnect` while a verb is still inside the host
  after its `still_running` reply. The suites are released only after the verb returns, or never if
  the fence times out.
- [ ] **Live:** install with the receipt (the operator approves). Run 5 routed ids through
  `menu_command`, each with its `read_timeline` read-back, because B3's harness does not exist yet.
  Read `maxConcurrentTicks` after 60 s of playback and 60 s idle. Then disable and re-enable the
  surface in Preferences 5 times during playback. Premiere must stay up, and the lifecycle log must
  show 5 disconnects and 5 connects.
- [ ] **Perf:** time spent inside `tick()` with an empty queue, p95 over 1,000 ticks. Not measured
  on trunk. Measure it there first. The tick interval itself cannot show a cost this small, because
  it is Premiere's timer and moves by about 1 ms. Failing number: more than 10 µs above trunk.

## B1. Typed native registry and per-id proof gate

- [ ] **Depends on:** trunk.
- [ ] **Files:** `cutdeck/native_registry.py` (new), `cutdeck/native_routes.py`,
  `docs/research/native-proofs.json` (new), `tools/premiere/ledger.py` (reads proofs and stops
  carrying them over), `tests/test_native_registry.py` (new), `tests/test_cutdeck_native_commands.py`.
- [ ] **One change:** `PROVEN` and `MENU` become one table of `CommandSpec`. Proofs live in
  `native-proofs.json`, and `prove-native` (B3) is their only writer. `command_for` returns a `Route`
  only for a spec with a proof whose effect is SAME_AS_MENU or EFFECT_READ. A proof's table hash must
  equal the running one, except that a null hash (every imported proof) routes until B3b. B3b then
  makes the gate require a non-null, matching hash.
  The types are in [design/protocol-architect.md](design/protocol-architect.md) section 3. Proofs
  sit in their own file, not in the ledger. The ledger is a generated 1.25 MB file that `ledger.py`
  reads, changes and writes back, and a second writer would share that state.

  Every imported proof has `foreground: unasserted` and `table_hash: null`. The source runs checked
  neither, and stamping today's hash would claim a measurement nobody made. Every imported proof
  records `panel: timeline`, because every gap-probe case ran with focus null straight after
  `open_sequence` (90 of 90 replies show `focus: None`). `ExecuteCommand` acts on the focused panel.
  So `command_for` routes an id only when it can put that panel in focus first, and otherwise it
  refuses. Until B4, that means `open_sequence` before every native call. The imported proofs come
  from these sources:
  - 58 SAME-AS-MENU and 2 SAME-AS-MENU UNDO-INCOMPLETE rows from the gap probe's
    `native_replay.json`, counted on 2026-12-03 (60 of the 62 routed ids).
  - `addvideotrack` and `deletetracks.empty` from `native_extra_part1.json`, because
    `cutdeck/commands/native.py` already calls them.
  - `cmd.edit.copy` from run `20261203-122500-bridge-copy`, which told the routes apart through a
    paste.

  `cmd.edit.undo` leaves routing. Until B2 it runs on the menu route. The registry then routes 63
  ids.
- [ ] **Visible result:** `python pp.py help native_command` lists each routed id with its proof run,
  date and panel. Deleting one proof row sends that id back to the menu route.
- [ ] **Unit:** `test_native_registry.py` fails when a routed id has no proof, or when a proof's
  effect is not one that routes. Mutation check: delete one proof and the test fails. Trunk baseline
  (`evidence/guardrail_baselines.py`, gate 1): **62 of 62 routed ids have no proof record.** Passing
  number: 0 of 63. This number is bookkeeping. It proves that every routed id points at a recorded
  run. It does not prove that the run checked the foreground or the build. B3's harness adds those
  checks.
- [ ] **Live:** on a scratch copy, `menu_command "Sequence > Add Edit"` replies `route: native`. The
  helper runs `open_sequence` first, as the proof's panel requires, and `read_timeline` shows the
  cut. An id whose proof panel the helper cannot focus is refused, not sent.
- [ ] **Perf:** none. It is a dict lookup.

## B2. One deny file for every route; native Undo by receipt only

- [ ] **Depends on:** B1.
- [ ] **Files:** `cutdeck/deny.json` (new), `cutdeck/menu.py`, `cutdeck/keys.py`,
  `tools/premiere/ledger.py`, `cutdeck/native_bridge.py`, `cutdeck/commands/native.py`,
  `cutdeck/native_routes.py`, `tests/test_deny.py` (new), `tests/fixtures/premiere-27.0-commands.json`
  (copied from `evidence/command-table-27.0.0.88.json`).
- [ ] **One change:** one data file holds every deny class. `menu.BLOCKED`, `keys.BLOCKED`,
  `ledger.py`'s rules and the plugin's `neverRun` (B5) all load it. Each class carries `name`,
  `reason`, `routes` and match fields (ids, id prefixes, id substrings, name suffixes, menu
  prefixes). The file holds no regex, so B5 can generate a C++ header from it. The `routes` field
  exists because the lists disagree today. The classes are:
  - dialog: a name ending "...". Also bare-id names that open a dialog (`cmd.edit.preferences.*`,
    `managepresets`, `settingsviewer`).
  - project lifecycle: open, close, `wingtip.closeproject`, new, import, export, revert, quit.
  - save: `cmd.file.save*`, `saveallprojects`, `wingtip.saveproject`.
  - history and undo: `cmd.history.*`, `cmd.edit.undo`, `cmd.edit.redo`, on the native route only.
    The menu and key routes keep Edit > Undo, because `dialog.py`, `driver_commands.py`,
    `multicam.py`, `premiere_ui.py` and `commands/native.py` tell agents to recover with it.
  - long-running inside `Update()`: `cmd.sequence.preview*`, `renderandreplace`,
    `cmd.track.bidirectional`, `.forward`, `.backward`.
  - AI or credit-spending: every id the ledger's `AI_RULE` matches (assistant, generative, Enhance
    Speech and Audio, translation, credit, Firefly and more), plus `25rangeselection`,
    `generatecaptions`, `transcribeasset`, `transcript.generaterandom`, `18smartselection`,
    `add.to.mask.or.selection`, `subtract.from.mask.or.selection`, and `cmd.color.autotone` until it
    is shown to be local.
  - the ledger's user rules (`USER_RULE_NAME`, `USER_RULE_PATH`): export, quit, close, open,
    save-as, revert, import.
  - recording: `cmd.transport.record`, `cmd.timeline.voiceover.track.record`.
  - mask edits that open a dialog or delete: `cmd.edit.rename.mask.or.selection` (both contexts),
    `cmd.colortools.delete.mask.or.selection`.
  - destructive cleanup: `deletewithoptions`, `sidenav.deletebin`, `removeunused`,
    `consolidateduplicates`, `workspace.delete`, `deletevideopreviews`,
    `deleteworkareavideopreviews`, `aeify`.

  The deny list sets only the minimum that is refused. The allow side is B1's registry, checked
  inside `native_bridge.call`, so `commands/native.py` and `native_routes.py` cannot bypass it to
  reach `cmd.run`. An id outside the registry is refused with class `unregistered`. The one
  exception is B3's `ProofSession` on a scratch copy, for an id that `deny.json` classes as
  probe-allowed. Every one of the 1,486 rows is classed as denied (with its class) or probe-allowed,
  so an unclassified id is refused everywhere. Refusing every id outside the registry also refuses
  the bare-id dialogs that no name rule can find. It also refuses the 37 ids that the helper log
  shows were sent through free-form `native_command` and that no proof covers. Most of those ids are
  the gap probe's. The PR lists them, and B9 proves the ones worth keeping. Native Undo runs only as
  `native_undo(receipt)`. The receipt comes from a native write whose read-back showed a change
  while one project was open.
- [ ] **Visible result:** `pp.py native_command command=cmd.file.save` replies `denied` with class
  `save`. An id outside the registry replies `denied` with class `unregistered`. `pp.py native_undo`
  with a receipt from `add_video_track` restores the track count.
- [ ] **Unit:**
  - Every row of the 1,486-row fixture is classed exactly once, as denied or probe-allowed.
  - Every must-deny id in the fixture is refused on every route its class names.
  - No registry id is denied.
  - Menu Edit > Undo still runs.
  - `menu.BLOCKED` and `keys.BLOCKED` give the same sets as before, except where `deny.json` widens
    them on purpose. The PR lists each widening.

  Trunk baseline (`evidence/guardrail_baselines.py`, gate 2): **45 of 108 must-deny ids pass the
  v0.1 rule.** The must-deny set is the union of the ledger's own refusal rules and a regex written
  for this plan, so the gate cannot pass just by agreeing with `deny.json`. Passing number: 0.
- [ ] **Live:** on a scratch copy:
  - `native_command cmd.file.save` replies `denied`, and the `.prproj` modified time does not change.
  - **(OK)** `add_video_track`, then `native_undo` with its receipt: the track count returns.
    `native_undo` with no receipt is refused.
- [ ] **Perf:** none. It is one lookup before the pipe.

## B3. `cdv.py prove-native`: one rerunnable proof per command

- [ ] **Depends on:** B1, B2.
- [ ] **Files:** `.claude/skills/verify-cutdeck/scripts/cdv.py`,
  `.claude/skills/verify-cutdeck/SKILL.md`, `cutdeck/win_input.py` (a foreground bracket),
  `cutdeck/native_registry.py` (`ProofSession`), `docs/research/native-proofs.json`,
  `docs/PREMIERE_FACTS.md`.
- [ ] **One change:** `cdv.py prove-native <id>...` mints a `ProofSession` after its scratch checks.
  Then it runs these steps for each id:
  1. Check that only the run's copy is open. Check that the live helper's command log shows no other
     caller in the last 30 min.
  2. Record the foreground HWND. The bracket opens here, before any focus step, so a foreground
     change made by `open_sequence`, by the focus route or by the command itself counts.
  3. Put the spec's panel in focus with the harness's own calls, not `keys.run_focused`, which still
     brings Premiere to the front until B4. The timeline is focused by calling `open_sequence`
     directly. Any other panel is focused by Bridge `uif.window.<Panel>` with the bare id. Before B4
     lands, B3 proves timeline-panel ids only.
  4. Read the state that the spec's `readback` names: a `read_timeline` field, a `prproj_reader`
     field after a save, a `read_frame` diff, a menu check mark, or a mixer or Lumetri get.
  5. Send the verb. It is `cmd.run`, or a native verb for families such as transport (B12).
  6. Read back until the change shows or 2 s pass. Record the time from send to the first read that
     shows the change. That time is the confirmed-effect latency.
  7. Check the foreground HWND. If it changed, the verdict is FAIL, or INCONCLUSIVE if the user was
     typing. `GetLastInputInfo` is recorded but is not part of the verdict. It moved in all 4
     behaviour rows of probe b2, and PREMIERE_FACTS calls it non-evidence.
  8. Restore without Undo. Use the command's proven inverse where one exists, such as nudge left
     after nudge right, or a second toggle. Otherwise reopen a fresh fixture copy for the next id.
     Undo runs only under one standing OK that the operator gives per run.
  9. Write the `Proof`, keyed by (context, id), to `native-proofs.json`. `prove-native` is the
     file's only writer. The proof holds its panel, foreground verdict, table hash and latency.
     Regenerate the PREMIERE_FACTS "Native proofs" table from the file.

  Ids outside the registry run here only if `deny.json` classes them as probe-allowed (see B2). The
  gap probe's `native_replay.py` logic, gitignored today, moves here.
- [ ] **Visible result:** `cdv.py prove-native cmd.timeline.nudge.right.one` prints PASS with the
  before and after read, and writes one proof with `foreground: kept`.
- [ ] **Unit:** fake-Premiere tests cover each verdict: PASS, FAIL (no change), FAIL (foreground moved
  during the focus step), INCONCLUSIVE (the user typing), REFUSED (denied or unclassified id, a
  second project open, another caller in the log).
- [ ] **Live:** prove `cmd.timeline.nudge.right.one`, which has no earlier proof, and re-prove 5
  imported ids, one per read-back kind. The other 58 re-proofs are B3b.
- [ ] **Perf:** two numbers.
  - Confirmed-effect latency per proof, the epic's real per-action cost. Trunk has no number, and
    this PR produces the first. The number is reported, not gated, until B3b has 63 of them.
  - Median wall time per id. Not measured on trunk. The gap probe logged dispatch time (`seconds`,
    0.011 s for Add Edit) but not the time per case. Measure it from `native_replay.log` timestamps
    before building. Failing number: a median above 30 s per id, fresh-copy restores included.

## B4. Background panel focus for the native route

- [ ] **Depends on:** B3.
- [ ] **Files:** `cutdeck/keys.py`, `cutdeck/native_routes.py`, `cutdeck/native_registry.py`,
  `tests/test_cutdeck_keys.py`, `tests/fakes/premiere_input.py`, `docs/PREMIERE_FACTS.md`.
- [ ] **One change:** when a command takes the native route, `run_focused` sets focus without
  touching the foreground.
  - `open_sequence` focuses the timeline, with no `_bring_to_front` after it, and the active
    sequence is read back.
  - Bridge `cmd.run global uif.window.<Panel>` focuses any other panel, using the bare id.
  - The registry holds each panel's focus id as a proved spec. The 4 forms that misbehaved stay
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
  `open_sequence`). Measure it live before building. Failing number: any value above 0.

## B3b. Re-prove the imported ids

- [ ] **Depends on:** B3, B4 (so each re-proof runs on the real, background focus route).
- [ ] **Files:** `docs/research/native-proofs.json`, `docs/PREMIERE_FACTS.md` (regenerated).
- [ ] **One change:** run `prove-native` over the 58 imported ids that B3 did not re-prove. A
  verdict that matches its import turns `foreground: unasserted` into `kept` and stamps the table
  hash. A mismatch is a finding, and the id leaves routing.
- [ ] **Visible result:** `pp.py help native_command` shows no `unasserted` proof.
- [ ] **Unit:** the B1 gate tightens to `foreground: kept` and a non-null table hash.
- [ ] **Live:** the run itself, one queue on one scratch copy.
- [ ] **Perf:** total run time. Failing number: a median above B3's 30 s per id.

## B5. Plugin v0.2 dispatch: cached index, generated deny list, table hash

- [ ] **Depends on:** S1, B2 (it generates its deny header from `cutdeck/deny.json`), B3 (its live
  box uses `prove-native`).
- [ ] **Files:** `tools/native-cutdeck/CutDeckBridge.cpp`, `tools/native-cutdeck/build.ps1`
  (generates `DenyList.h`), `tools/native-cutdeck/ProbeHost.cpp`, `tools/native-cutdeck/README.md`,
  `tests/test_native_bridge.py`.
- [ ] **One change:**
  - `cmd.run` looks up `(context, command)` in a hash index. The plugin builds the index once per
    connect. On a miss, it rebuilds the index before it answers `not_found`.
  - The plugin computes the command-table hash when it builds the index and reports it in
    `host.info`. A request carrying `expect_table` is refused with `build_mismatch` when the hashes
    differ.
  - The deny check uses the generated header in place of `neverRun`'s word rule.
- [ ] **Visible result:** `native_command` replies as before. `host.info` shows `version 0.2.0` and
  the table hash.
- [ ] **Unit:**
  - The harness and the Python evaluator refuse the same set over the 1,486-row fixture.
  - A miss rebuilds the index.
  - An `expect_table` mismatch is refused.
  - All 21 existing checks pass.
- [ ] **Live:** install with the receipt (the operator approves the reinstall). Re-prove 5 routed
  ids with `prove-native`.
- [ ] **Perf:** time inside the tick for one `cmd.run`, p95 over 100 calls with a fixed id mix. The
  mix has ids near the start, middle and end of the table, plus misses. Trunk has only two single
  samples (probe c: 2.0 ms for `addvideotrack`, 5.3 ms for a miss), so measure the same mix on trunk
  first. Target: p95 under 0.2 ms over 100 calls. Failing number: p95 at or above 0.5 ms.

## B7. ColorGrade verbs

- [ ] **Depends on:** B3, B5.
- [ ] **Files:** `tools/native-cutdeck/CutDeckBridge.cpp`, `ProbeHost.cpp` (a fake ColorGrade
  suite), `README.md`, `cutdeck/commands/native.py` (`native_colorgrade`), `docs/PREMIERE_FACTS.md`.
- [ ] **One change:** register `ControlSurfaceSuite` 3 and the plugin ColorGrade suite, as the probe
  build did, so the host hands out a real ColorGrade ref. Add the verbs `colorgrade.list` (operation,
  module), `colorgrade.get`, `colorgrade.set {to}`, `colorgrade.reset` and `colorgrade.bypass`. The
  SDK takes only deltas, so `set {to}` reads the value in the same op and applies the difference.
  Sending it twice changes nothing. A write is read back on a later tick.
- [ ] **Visible result:** `pp.py native_colorgrade` lists the 19 Adjust parameters.
- [ ] **Unit:** a harness check for each verb against the fake suite, plus the error path (no active
  operation gives kSPBadParameterError).
- [ ] **Live:** on a scratch clip, run `prove-native cmd.colortools.addadjustoperation`. Then
  `colorgrade.list` must show an active Adjust operation. Then:
  1. `get` Exposure.
  2. `set {to: start + 0.5}`, and read it on the next tick and through `read_timeline
     effects=params`.
  3. `set {to: start}` and read back the starting value exactly.

  This is the first value read or written on a graded clip. If it fails, the verbs ship read-only and
  the write stays unproven.
- [ ] **Perf:** a one-parameter write, from request to the confirmed value. Trunk has no ColorGrade
  route, so the baseline is the Lumetri equivalent (`lumetri.set` delta plus a get on the next tick).
  It is not measured yet, so measure it on trunk first. Expected about 2 ticks (inferred from the
  10.35 ms tick). Failing number: a median above 25 ms.

## B10. Event stream on a second pipe

- [ ] **Depends on:** S1 (its `maxConcurrentTicks` number and host fence), B5. The TLA+ model of
  this exact design (`design/tla/Merged.tla`) holds all its rules with S1's host fence and the gap
  stamping below.
- [ ] **Files:** `tools/native-cutdeck/CutDeckBridge.cpp`, `ProbeHost.cpp`, `README.md`,
  `cutdeck/native_bridge.py` (`events()`), `cutdeck/helper` fan-out over ws:7891,
  `tests/test_native_bridge.py`.
- [ ] **One change:** the merged design in [design/events-judge.md](design/events-judge.md). The
  cross-judge chose arena-1, 23 to 17.
  - **Pipe:** `\\.\pipe\CutDeckNativeEvents`, duplex and overlapped, one instance, remote clients
    rejected, 64 KB buffer. One read always stays pending, so a dead client frees the pipe even when
    Premiere is idle.
  - **Ring:** a static lock-free queue (many writers, one reader) of 1024 slots of 64 bytes. Every
    callback, on any thread, only copies its arguments into a slot and signals a static event. It
    does not allocate, lock or log.
  - **Overflow:** drop the newest event and count it. Adjacent `transport.time` events in one drain
    merge into the last. Nothing else merges.
  - **Gaps:** the sender stamps each sent event `seq + 1`. It reports drops as their own `gap`
    line, and only when a drain finds the ring empty; if a slot was claimed meanwhile, it puts the
    count back. The judge's `seq += 1 + dropped` folded a drop into an older event's stamp, so a
    client that re-read at the gap then applied an older event and kept a wrong cache (TLA+ re-model,
    [design/tla/merged-results.md](design/tla/merged-results.md)). `epoch` changes when the plugin restarts.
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
  - 9 threads fire `SetTimeDisplay` while the host thread fires state edges. `seq` is contiguous, the
    order within each thread is kept, and every edge arrives.
  - No client, a client that never reads, a flood past 1024, and a second client. The client that
    never reads is kicked at 2 s, and its reconnect gets `hello`. The `seq` jump equals the drop
    count. The second client gets `busy`.
  - `Disconnect`, `DeletePluginInstance` and `Shutdown` while the 9 threads fire and a write is
    pending. The sender is joined within 1 s, and no string-suite call happens after release.
  - Callback p99 is under 20 µs.
- [ ] **Live:** on a scratch copy:
  - Play 10 s. The time-event count matches probe d's rate, and `seq` is contiguous.
  - A mute with the Audio Track Mixer button gives a `mixer.state` event.
  - A Lumetri change gives `lumetri.changed`.
  - A client that stops reading during playback is kicked within 2 s.
  - Quitting Premiere with a stalled client exits cleanly, and the lifecycle log shows `disconnect`.
- [ ] **Perf:** two numbers.
  - Callback cost inside Premiere's threads. Trunk baseline: the v0.1 callbacks do nothing, and probe
    d's recorder (a mutex and a deque) was not timed. Failing number: p99 above 20 µs in the harness.
  - Time inside `tick()` during 10 s of playback, p95, with a stalled client against no client. Both
    are measured on the B10 build. Failing number: the stalled-client p95 more than 10 µs above the
    no-client p95.

## B6. `batch` verb and `to` setters

- [ ] **Depends on:** C1, B5.
- [ ] **Files:** `tools/native-cutdeck/Json.h` (arrays of flat objects), `CutDeckBridge.cpp`,
  `ProbeHost.cpp`, `README.md`, `cutdeck/native_bridge.py` (`batch()`), `cutdeck/commands/native.py`,
  `.claude/skills/verify-cutdeck/scripts/cdv.py` (`--batched`), `tests/test_native_bridge.py`.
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
  - `cmd.run` inside a batch is allowed only for ids whose proof has `batched: true`. This PR adds
    `prove-native --batched`, which runs the id twice inside one batch, reads back, and writes that
    flag.
  - The read-back goes in the next request. The reply's `tick.seq` shows that the read-back ran
    later.
- [ ] **Visible result:** `pp.py native_lumetri` takes several parameters in one call.
- [ ] **Unit:** the harness repeats probe c's cases (op k fails with and without stop, budget stop).
  It adds a bad id at op k that runs 0 ops, each parse refusal, and a v0.1 plugin refusing `ops`. The
  client answers that refusal by sending the ops as single lines.
- [ ] **Live:** probe c's fader batch (4 channels, a bad channel in the middle) and 15 Lumetri `to`
  writes, read back exactly on the next request and restored. Sending the same batch twice leaves the
  values unchanged.
- [ ] **Perf:** 15 Lumetri writes, from request to reply. Trunk baseline: 15 single Lumetri calls,
  not yet measured. Probe c measured 156.6 ms for 15 single no-ops, so about 15 ticks is expected.
  Measure it on trunk first. Target: one batch at or under 15 ms (probe c: 11.8 ms). Failing number:
  above 25 ms.

## B8. `multicam_cut` on the Bridge

- [ ] **Depends on:** B3, B4.
- [ ] **Files:** `cutdeck/multicam.py`, `cutdeck/native_registry.py`,
  `tests/test_cutdeck_multicam.py`, `docs/PREMIERE_FACTS.md`.
- [ ] **One change:** the angle switch uses `cmd.multicam.choosenocut.camera<N>` through the Bridge
  after `select_clips` and timeline focus (B4), and no longer goes through the menu. An `IsMulticam`
  check read from a save replaces the `menu.items()` scan. Today `multicam_cut` takes camera names
  and matches them against menu paths. `choosenocut.camera<N>` takes an index, so the new path maps
  each name to its track index from the saved multicam source. The save loop stays as the read-back.
- [ ] **Visible result:** `multicam_cut` runs with another app in front.
- [ ] **Unit:** the fake shows 0 foreground calls and the same cut list as before.
- [ ] **Live:** first run `prove-native` on the multicam batch: `choosenocut.camera1` and `.camera2`,
  `choose.camera.2`, `next.camera`, `previous.camera`, `cmd.clip.multicam.toggle`. Then repeat the
  cut list of the 2026-12-03 run 20261203-131817 on a scratch copy. The saved `camera` per segment
  must equal that run's.
- [ ] **Perf:** two numbers, both measured on trunk's `multicam_cut` before building.
  - Foreground grabs per angle switch. Trunk: about 2, read from the code (`multicam.py:92-148`), not
    yet measured. Failing number: above 0.
  - Wall time per cut. Trunk: not yet measured. Failing number: slower than trunk's median.

## B9a-c. Family proof batches

Each family adds registry rows and their read-back adapters. `prove-native` proves them one id at a
time. The code is written in parallel worktrees, one family each, and the live proofs run in one
queue. The lists come from the four family readers in this run. Their reports are in
[design/families/](design/families/).

- [ ] **B9a timeline** (depends on B3): `addvideotrack` and `deletetracks.empty` (re-proved with the
  foreground asserted), `nudge.right.one`, `nudge.up`, `rippletrimpreviousedittoplayhead`,
  `tlnav.select.clip.at.playhead`, `tlnav.select.next.clip`, `timeline.paste.to.same.track`,
  `edit.label.7` (read after a save), and `togglelockvideotracks` (read after a save, then toggled
  back). `read_timeline` has no lock or label field, so the label and lock ids read a saved copy. Track
  targeting has no field in `prproj_reader` either, so `toggle.target.*` waits for a reader change.
- [ ] **B9b color** (depends on B4 and B7; these ids live in the `color` context):
  `togglelumetribypass`, `resettone`, `clipgrid.pastegradetoclip.andreplace`,
  `edit.clipgrid.pastegradetoclip`, `addadjustoperation`, `resetoperation`, `set.colorgrade.marker`
  and `invert.mask`.
- [ ] **B9c audio and QC** (depends on B4; the monitor ids live in the `program.monitor` context):
  the four `nudgevolume*` ids, read through the Volume Level in `read_timeline effects=params`, plus
  `togglesafearea` and `output.composite`, read through the menu check mark. `cmd.monitor.rulers`
  and `cmd.monitor.guides` are left out, because the ledger refuses them by rule as preference
  changes. Open question: do monitor toggles act without Program Monitor focus?

For each family:
- **Unit:** the B1 gate passes on the new rows.
- **Live:** one `prove-native` PASS per id. An id that fails stays out with its FAIL proof.
- **Perf:** none of its own. Dispatch cost belongs to B5, and each proof records the latency per id.

## B11. Mixer components, meters and automation

- [ ] **Depends on:** B6, B10.
- [ ] **Files:** `tools/native-cutdeck/CutDeckBridge.cpp`, `ProbeHost.cpp`, `README.md`,
  `cutdeck/commands/native.py` (`native_mixer` gains the new verbs), `tests/test_native_bridge.py`.
- [ ] **One change:** verbs for the mixer calls that the header offers and v0.1 leaves out:
  `HasComponent`, `GetComponentName`, component parameter get, `set {to}` and bypass,
  `GetChannelMeterValues`, and `GetAutomationMode` and `SetAutomationMode`. Meters reach the client
  as B10 events at a fixed rate, not as polled calls.
- [ ] **Visible result:** `pp.py native_mixer verb=components channel=1` lists a track's inserts.
- [ ] **Unit:** harness checks for each verb against the fake mixer suite, with the error paths.
- [ ] **Live:** on a scratch copy with one Parametric EQ on a track, list the inserts, set one band
  with `{to}`, and read it back on the next request. Collect meters during 5 s of playback.
- [ ] **Perf:** meter events per second delivered. Trunk baseline: 0, because v0.1 has no meter
  verb. Failing number: below 10 per second.

## B12. `Navigate` and the rest of the transport actions

- [ ] **Depends on:** B3, B5.
- [ ] **Files:** `tools/native-cutdeck/CutDeckBridge.cpp`, `ProbeHost.cpp`, `README.md`,
  `cutdeck/commands/native.py` (`native_transport`), `cutdeck/native_registry.py`,
  `.claude/skills/verify-cutdeck/scripts/cdv.py` (transport verbs in `prove-native`).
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
  own success measure, such as a grade match score, loudness targets or the user's own corrections.
  They do not belong in a transport epic. Proposed issues:
  1. Shot matcher on Transmit plus ColorGrade (after B7).
  2. Mix assistant on meters and automation (after B11).
  3. Visual QC gate on monitor toggles plus `read_frame` (after B9c).
  4. Workflow observer #131 on the event stream (after B10).
- **The persistent command connection is kept out.** At most one job is live at a time, because
  `answer()` blocks for each line. One live job keeps the SDK calls serial while tick overlap is
  unproven, and it lets a batch's leading reads see every earlier write. A held connection on the
  one pipe instance would also block other sessions. The cost of opening the pipe falls inside the
  tick wait. 50 single calls took 520 ms, which is 50 ticks. Two numbers would reopen the question,
  and only once S1 shows `maxConcurrentTicks` is 1. One is more than 1% of write-then-read pairs
  needing a second read tick. The other is a `busy` wait p95 above one tick with several helper
  sessions running. See [design/protocol-architect.md](design/protocol-architect.md) section 2.
- **Client op ids for deduplication are not adopted.** A reply of `ok` means dispatched, not done,
  so a dedup table would give false confidence. The setters converge instead (`set {to}`), and
  recovery always reads back.
- **Keyframe interpolation setters** (`cmd.effectcontrols.interpolation.*`). There is no proven way
  to select a keyframe. Only `cmd.timeline.interpolation.delete` is a candidate, for a later B9
  batch.
- **Mask tracking, rendering, generative tools, history steps.** B2 denies them. Mask tracking would
  need an asynchronous job with cancel that never runs inside `Update()`. That job would be its own
  issue.
- **Marker suite.** It does not see sequence markers on 27.0. Markers stay on UXP.
- **`breakouttomono`, `audiocategorization`, `graphicsinspector.*`, `titler.*` and the
  `cmd.audiomixer.*` toggles.** Denied until a read-back exists.

## What stays unproven

- Whether two `Update()` calls overlap. S1 measures it, and B10's fence assumes they can until then.
- Whether Premiere calls Disconnect during an `Update()` or a callback. S1 and B10 guard against it
  without knowing.
- The TLA+ paths in S1 come from a model and code reading. They were not reproduced live. S1's unit
  box reproduces them in the synthetic host first.
- The merged-design model (`design/tla/Merged.tla`) holds every rule with S1's host fence. It leaves
  out: connecting again after a Disconnect (events left in the static ring, a callback still stuck
  from an expired fence); the DLL unloading while a call is stuck in the host, which only pinning
  the module would prevent; Shutdown without a Disconnect first; memory ordering weaker than
  sequentially consistent; ring wrap-around; partial pipe writes; and the host's own thread safety.
  The model also assumes the string copy happens before a slot is claimed. A copy that hangs after
  the claim would block the sender for good.
- ColorGrade values on a graded clip (B7's live box).
- How many undo steps one batch makes. Measuring it needs Undo, and Undo needs the operator's OK.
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
