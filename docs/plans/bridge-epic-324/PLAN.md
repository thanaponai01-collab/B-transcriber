# CutDeck Bridge epic (#324): plan

Goal: agents drive more of Premiere in the background through CutDeck Bridge. Each action costs
about one host tick (10 ms), takes no foreground and no input, and the routing table holds no
command without its own live proof.

This file is the plan. It builds no feature. The evidence behind each claim is in
[evidence/](evidence/), the measured facts are in [grounding.md](grounding.md), and the decision log is
[decisions.tsv](decisions.tsv). Probe code is in [probe/](probe/). It is throwaway and never merges as
product code.

## What changes

- **Commands move into a typed registry with proof status.** Today routing reads a dict of 62 ids.
  None of those ids carries a proof of its own. The registry routes only ids with a LIVE native proof
  on the running build, and a test enforces that.
- **The deny list becomes one data file.** Python and the plugin both enforce it. Today 30 of 59
  must-deny commands pass the plugin's word rule, among them Save, Close Project, Clear History,
  the render commands, mask tracking and Generative Extend.
- **One harness proves each command.** It writes the proof, so a new route costs one harness run,
  not a hand-built probe.
- **Panel focus stops taking the foreground.** `uif.window.<Panel>` through the Bridge moves
  Premiere's focus while it stays in the background (probe b).
- **The plugin reaches v0.2.** It caches the command table, adds a `batch` verb that is not atomic
  (probe c), adds ColorGrade verbs (probe a), and pushes events (probe d).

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
  (`cutdeck/keys.py:223`), and every other panel goes through the key route, foreground first. B4
  removes both for the native route.
- **"Suite3 upgrade".** In the 27.0 headers `ControlSurfaceSuite1`, `2` and `3` are one struct. The
  change is a registration version and a real `GetColorGradeRef`, not a new layout.

## PR ids in landing order

| # | PR | Depends on | Risk it retires |
|---|---|---|---|
| B0 | This plan and the probe evidence (docs only) | trunk | the four premises |
| B1 | Typed native registry and per-id proof gate | trunk | unproven ids in the routing table |
| B2 | Deny list as one data file, enforced in Python; Undo only after a confirmed change | trunk | a denied class reaching `cmd.run` |
| B3 | `cdv.py prove-native`: one rerunnable proof per command | B1, B2 | hand-built probes |
| B5 | Plugin v0.2 dispatch: cached command index, shared deny list, `Update()` overlap counter | B2 | tick stalls; overlapping ticks |
| B7 | ColorGrade verbs (Suite3 registration) | B5, B3 | values on a graded clip |
| B4 | Background panel focus for the native route | B1, B3 | foreground theft |
| B6 | `batch` verb and verified setters | B5 | 15 tweaks as 15 ticks |
| B10 | Event stream (ring and event pipe) | B5, TLA+ model | polling; a callback crashing Premiere |
| B8 | `multicam_cut` on the Bridge | B3, B4 | 2 foreground grabs per angle switch |
| B9a-c | Family proof batches: timeline (10), color (8), audio and QC (8) | B3 (B9b also needs B7) | routes nobody proved |
| B11 | Mixer components, meters and automation verbs | B6, B10 | DSP control |
| B12 | `Navigate` and the rest of the transport actions | B3, B5 | small gaps |

The order puts the gates and the lever first (B1 to B3), then the riskiest live unknowns: overlapping
ticks (B5), graded-clip values (B7) and callback concurrency (B10).

```
trunk ─┬─ B0
       ├─ B1 ─┬──────────── B3 ─┬─ B4 ─── B8
       └─ B2 ─┼─ B5 ─┬─ B7 ─────┤         │
              │      ├─ B6 ─────┼─ B11    │
              │      └─ B10 ────┘         │
              └──────────────── B9a,b,c ◄─┘ (each needs B3; B9b needs B7)
               B12 needs B3 and B5
```

Independent from trunk: B0, B1, B2. B5 needs B2 only. B1 and B2 touch different files and can land
in either order.

**Live work runs one PR at a time.** There is one Premiere. Code and reading fan out: B9a to B9c
are written in parallel worktrees, one family each, and proved one after another on one scratch
copy. Every plugin PR (B5, B6, B7, B10, B11, B12) needs an admin reinstall and a Premiere restart.
The operator approves each reinstall. Land them in the order above so that each install carries one
change.

**Review-gated** (an interaction changes, so the operator reviews before merge): B2 (Undo moves
behind a token), B4 (focus behaviour), B8 (`multicam_cut`).

---

## B1. Typed native registry and per-id proof gate

- [ ] **Depends on:** trunk.
- [ ] **Files:** `cutdeck/native_registry.py` (new), `cutdeck/native_routes.py`,
  `docs/research/native-proofs.json` (new), `tests/test_native_registry.py` (new),
  `tests/test_cutdeck_native_commands.py`.
- [ ] **One change:** `PROVEN` and `MENU` become one table of `CommandSpec(id, context, focus,
  readback, risk, proof)`. `risk` is `allow`, `guarded(<guard>)` or `deny(<reason>)`. `proof` is
  `None` or `Proof(run, verdict, build, date)`. `native_routes.command_for` routes an id only when
  `risk` is not deny, `proof.verdict == "LIVE"` and `proof.build` equals the running build (doctor's
  command-table hash). The 62 current ids get their proof from the 2026-12-03 gap-probe run:
  the per-id verdicts are copied from the gitignored `native_replay.json` into the committed
  `native-proofs.json`.
- [ ] **Visible result:** `python pp.py help native_command` lists each routed id with its proof
  date. Removing one proof row turns that id back to the menu route.
- [ ] **Unit:** `test_native_registry.py` fails when any routed spec lacks a LIVE proof for the
  current build. Mutation check: delete one proof and the test fails. Baseline measured on master
  711d88a9: **62 of 62 routed ids have no per-id proof record**
  (`evidence/guardrail-baselines.txt`). Passing number: 0.
- [ ] **Live:** `menu_command "Sequence > Add Edit"`, focus null, on a scratch copy. It replies
  `route: native`, and `read_timeline` shows the cut.
- [ ] **Perf:** none needed (a table lookup). Check that `menu_command` over 20 calls stays within
  1 ms of trunk's median.

## B2. Deny list as one data file; Undo only after a confirmed change

- [ ] **Depends on:** trunk.
- [ ] **Files:** `docs/research/native-deny.json` (new), `cutdeck/native_bridge.py`,
  `cutdeck/commands/native.py`, `cutdeck/native_routes.py`, `tests/test_native_deny.py` (new).
- [ ] **One change:** the deny classes become data, each with its reason:
  - dialog (a name ending "..."; ids whose name is the bare id and opens a dialog, such as
    `cmd.edit.preferences.*`, `managepresets`, `settingsviewer`)
  - project lifecycle (open, close, `wingtip.closeproject`, new, import, export, revert, quit)
  - save (`cmd.file.save*`, `saveallprojects`, `wingtip.saveproject`)
  - history (`cmd.history.*`)
  - long-running inside `Update()` (`cmd.sequence.preview*`, `renderandreplace`,
    `cmd.track.bidirectional` and the other mask trackers)
  - generative or credit-spending (`24genextend`, `25rangeselection`, `generatecaptions`,
    `transcribeasset`, `18smartselection`, `add.to.mask.or.selection`, `subtract.from.*`)
  - destructive project cleanup (`removeunused`, `consolidateduplicates`, `workspace.delete`,
    `deletevideopreviews`)

  `native_bridge.call("cmd.run", …)` refuses a denied id before it opens the pipe. `cmd.edit.undo`
  and `cmd.edit.redo` leave raw `cmd.run`. Undo runs only through `native_undo(token)`, where the
  token comes from a native write whose read-back showed a change, while one project is open.
- [ ] **Visible result:** `pp.py native_command command=cmd.file.save` replies `denied` with the
  class name. `pp.py menu_command "Edit > Undo"` still works after a confirmed native change.
- [ ] **Unit:** `test_native_deny.py` loads the committed 27.0 command table fixture
  (`tests/fixtures/premiere-27.0-commands.json`, copied from `reads-44312.json`) and asserts that
  each must-deny id is refused, and that no routed registry id is denied. Baseline on master: **30
  of 59 must-deny ids pass the v0.1 rule** (`evidence/guardrail-baselines.txt`). Passing number: 0.
- [ ] **Live:** on a scratch copy, `native_command cmd.file.save` gives `denied`, and the
  `.prproj` modified time does not change. `add_video_track`, then `menu_command "Edit > Undo"`
  restores the track count. `menu_command "Edit > Undo"` with no token is refused.
- [ ] **Perf:** none (one dict lookup before the pipe).

## B3. `cdv.py prove-native`: one rerunnable proof per command

- [ ] **Depends on:** B1, B2.
- [ ] **Files:** `.claude/skills/verify-cutdeck/scripts/cdv.py`,
  `.claude/skills/verify-cutdeck/SKILL.md`, `cutdeck/win_input.py`, `docs/research/native-proofs.json`,
  `tools/adobe/check_routes.py`.
- [ ] **One change:** `cdv.py prove-native <id>...` runs these steps on the run's scratch copy for
  each id:
  1. Check that only the copy is open and that no other session called the helper in the last
     30 min.
  2. Run `open_sequence` and the spec's focus.
  3. Read the state the spec's `readback` names: a `read_timeline` field, a `prproj_reader` field
     after a save, a `read_frame` diff or a menu check mark.
  4. Record the foreground HWND and `GetLastInputInfo`.
  5. Send `cmd.run`.
  6. Read back until the change shows or 2 s pass.
  7. Assert the foreground is unchanged and the last-input time is unchanged. A change inside the
     window while the user was active gives INCONCLUSIVE, not FAIL.
  8. Write `Proof(run, verdict, build, date)` to `native-proofs.json` and a generated row to
     PREMIERE_FACTS "Native proofs".

  It never sends Undo or a history step unless the read-back confirmed a change and only one
  project is open. The gap probe's `native_replay.py` logic moves here.
- [ ] **Visible result:** `cdv.py prove-native cmd.timeline.nudge.right.one` prints PASS with the
  before and after read and writes one proof row.
- [ ] **Unit:** a fake-Premiere test (`tests/fakes/premiere.cjs` and the Python fakes) covers each
  verdict path: PASS, FAIL (no change), INCONCLUSIVE (input during the window), REFUSED (denied id,
  second project open).
- [ ] **Live:** re-prove 5 of the 62 routed ids and compare with their gap-probe verdicts (they must
  match). Prove B9a's `cmd.timeline.nudge.right.one` from nothing.
- [ ] **Perf:** wall time per id, measured on trunk first. Baseline: the gap probe's hand-driven
  replay took about 90 cases in one session. Measure per-case time from its log before building.
  Failing number: more than 30 s per id on the median.

## B5. Plugin v0.2 dispatch: cached index, shared deny list, overlap counter

- [ ] **Depends on:** B2 (it reads `native-deny.json`).
- [ ] **Files:** `tools/native-cutdeck/CutDeckBridge.cpp`, `tools/native-cutdeck/build.ps1`
  (generates `DenyList.h` from `native-deny.json`), `tools/native-cutdeck/ProbeHost.cpp`,
  `tools/native-cutdeck/README.md`, `tests/test_native_bridge.py`.
- [ ] **One change:** `cmd.run` finds `(context, command)` in a hash index built once per connect,
  and rebuilds it on a miss before it answers `not_found`. The deny check uses the generated list,
  which replaces `neverRun`'s word rule. `tick()` counts the ticks in flight at entry and keeps the
  maximum, and `host.info` reports it as `maxConcurrentTicks`. This answers probe d's open question
  before B10 depends on it.
- [ ] **Visible result:** `native_command` replies as before. `host.info` shows `version 0.2.0` and
  `maxConcurrentTicks`.
- [ ] **Unit:** the harness checks all 59 must-deny ids from the fixture table, a miss that rebuilds
  the index, and `maxConcurrentTicks` against a synthetic host that calls `Update` from two threads.
  All 21 existing checks pass.
- [ ] **Live:** install with the receipt (the operator approves the reinstall). Re-prove 5 routed ids
  with `prove-native`. Read `maxConcurrentTicks` after 60 s of playback and 60 s idle. If it is
  above 1, B10's model takes the overlapping branch.
- [ ] **Perf:** in-tick time of one `cmd.run`. Trunk baseline: 2.0 ms (addvideotrack) and 5.3 ms
  (`not_found`) in `evidence/probe_c.json`. Target: p95 under 0.2 ms over 100 calls. Failing number:
  p95 at or above 0.5 ms.

## B7. ColorGrade verbs

- [ ] **Depends on:** B5, B3.
- [ ] **Files:** `tools/native-cutdeck/CutDeckBridge.cpp`, `ProbeHost.cpp` (a fake ColorGrade
  suite), `README.md`, `cutdeck/commands/native.py` (`native_colorgrade`), `docs/PREMIERE_FACTS.md`.
- [ ] **One change:** register `ControlSurfaceSuite` 3 and the plugin ColorGrade suite, and hand out
  a real ColorGrade ref. Add the verbs `colorgrade.list` (operation, module), `colorgrade.get`,
  `colorgrade.set` (delta, as the SDK only offers deltas), `colorgrade.reset` and
  `colorgrade.bypass`. Writes reply `dispatched` and are read back on a later tick.
- [ ] **Visible result:** `pp.py native_colorgrade` lists the 19 Adjust parameters.
- [ ] **Unit:** harness checks for each verb against the fake suite, plus error paths (no active
  operation gives kSPBadParameterError).
- [ ] **Live:** on a scratch clip, `prove-native cmd.colortools.addadjustoperation`, then
  `colorgrade.list` shows an active Adjust operation. Next:
  1. `get` Exposure.
  2. `set` +0.5.
  3. Read the next tick, and the effect parameters through `read_timeline effects=params`.
  4. `set` −0.5.
  5. Read back the starting value exactly.

  This is the first value read or write on a graded clip. If it fails, the verbs ship read-only and
  the write stays unproven.
- [ ] **Perf:** a one-parameter write with read-back, from request to the confirmed value. Baseline:
  Lumetri delta plus next-tick get, measured on trunk first. Failing number: more than 2 ticks
  (25 ms) at the median.

## B4. Background panel focus for the native route

- [ ] **Depends on:** B1, B3.
- [ ] **Files:** `cutdeck/keys.py`, `cutdeck/native_routes.py`, `cutdeck/native_registry.py`,
  `tests/test_cutdeck_keys.py`, `tests/fakes/premiere_input.py`, `docs/PREMIERE_FACTS.md`.
- [ ] **One change:** when a command takes the native route, `run_focused` sets focus without
  touching the foreground. The timeline is focused by `open_sequence` with no `_bring_to_front`, and
  the active sequence is read back. Any other panel is focused by Bridge
  `cmd.run global uif.window.<Panel>`, using the bare id. The registry records each panel's id and
  the 4 forms that misbehave (`Timelines` on a focused timeline, `Timelines.0.0`,
  `Program Monitors.0.0`, `Color Controls.0.0`). The key route keeps its foreground path.
- [ ] **Visible result:** `native_command command=cmd.sequence.razorateditline.all focus=timeline`
  cuts while another app stays in front.
- [ ] **Unit:** the fake records each foreground call. The native route makes 0 and the key route
  makes 1. A focused-timeline case never sends the bare Timelines id.
- [ ] **Live:** probe b2's scenario as a `prove-native` case. With another app in front, focus
  Program, Timelines, Effect Controls, then Timelines, running Add Edit to All Tracks after each.
  It must cut only after Timelines, and the foreground must stay unchanged at every step.
- [ ] **Perf:** foreground changes per `native_command focus=timeline`, counted by the `win_input`
  bracket. Trunk baseline: 1 (`keys.py:223`). Measure it before building. Failing number: any value
  above 0.

## B6. `batch` verb and verified setters

- [ ] **Depends on:** B5.
- [ ] **Files:** `tools/native-cutdeck/Json.h` (arrays of flat objects), `CutDeckBridge.cpp`,
  `ProbeHost.cpp`, `README.md`, `cutdeck/native_bridge.py` (`batch()`), `cutdeck/commands/native.py`
  (`lumetri_set_exact`, `mixer_set_verified`), `tests/test_native_bridge.py`.
- [ ] **One change:** `batch {ops:[…], stop_on_error}` runs the ops in order inside one `Update()`.
  It returns one result per op, `ran`, `failed`, `stoppedAt` and `tickMs`. It is documented as
  **not atomic**: an op that fails leaves the earlier ops applied, and a read in the same batch does
  not see that batch's writes. A batch whose summed in-tick time passes 4 ms stops and reports
  `budget`. The setters read the current value, send the exact delta, and read it back on the next
  tick.
- [ ] **Visible result:** `pp.py native_lumetri` takes several parameters in one call.
- [ ] **Unit:** the harness repeats probe c's cases: k fails with and without stop, same-tick read,
  and budget stop.
- [ ] **Live:** probe c's fader batch (4 channels, a bad channel in the middle) and 15 Lumetri deltas
  with inverse restore, read back exactly.
- [ ] **Perf:** 15 Lumetri writes, from request to reply. Trunk baseline: 15 single calls, measured
  first (probe c gave 156.6 ms for 15 no-op singles). Target: one batch at or under 15 ms (probe c:
  11.8 ms). Failing number: above 25 ms. Also measure a pipe open in the client. A persistent
  connection is adopted only if the open costs more than 1 ms (see "Cut or deferred").

## B10. Event stream

<!-- EVENT-TRANSPORT: filled from the arena and the TLA+ model -->

## B8. `multicam_cut` on the Bridge

- [ ] **Depends on:** B3, B4.
- [ ] **Files:** `cutdeck/multicam.py`, `cutdeck/native_registry.py`,
  `tests/test_cutdeck_multicam.py`, `docs/PREMIERE_FACTS.md`.
- [ ] **One change:** the angle switch uses `cmd.multicam.choosenocut.camera<N>` through the Bridge
  after `select_clips` and timeline focus (B4), and no longer goes through the menu. An `IsMulticam`
  check read from a save replaces the `menu.items()` scan. The save loop stays as the read-back.
- [ ] **Visible result:** `multicam_cut` runs with another app in front.
- [ ] **Unit:** the fake shows 0 foreground calls and the same cut list as before.
- [ ] **Live:** first `prove-native` the multicam batch: `choosenocut.camera1` and `.camera2`,
  `choose.camera.2`, `next.camera`, `previous.camera`, `cmd.clip.multicam.toggle`. Then repeat the
  2026-12-03 run 20261203-131817 cut list on a scratch copy. The saved `camera` per segment must
  equal that run's.
- [ ] **Perf:** two numbers, both measured on trunk's `multicam_cut` first.
  - Foreground grabs per angle switch: trunk about 2. Failing number: above 0.
  - Time per cut: failing number is anything slower than trunk.

## B9a-c. Family proof batches

Each is registry rows plus their read-back adapters, proved with `prove-native` one id at a time.
The code is written in parallel worktrees, one family each. The live proofs run in one queue.

- [ ] **B9a timeline** (depends on B3): `addvideotrack`, `deletetracks.empty`, `nudge.right.one`,
  `nudge.up`, `rippletrimpreviousedittoplayhead`, `tlnav.select.clip.at.playhead`,
  `tlnav.select.next.clip`, `timeline.paste.to.same.track`, `edit.label.7` (needs a save),
  `togglelockvideotracks` (needs a save; toggle back).
- [ ] **B9b color** (depends on B3 and B7): `togglelumetribypass`, `resettone`,
  `clipgrid.pastegradetoclip.andreplace`, `edit.clipgrid.pastegradetoclip`, `addadjustoperation`,
  `resetoperation`, `set.colorgrade.marker`, `invert.mask`.
- [ ] **B9c audio and QC** (depends on B3): the four `nudgevolume*` ids, `monitor.guides`,
  `togglesafearea`, `rulers`, `output.composite`. Open question: do monitor toggles act without
  Program Monitor focus?

For each family: **Unit** is the B1 gate on the new rows. **Live** is a `prove-native` PASS per
id. Ids that fail stay out with their FAIL row. **Perf** is not applicable (dispatch is B5's).

## B11. Mixer components, meters and automation

- [ ] **Depends on:** B6, B10.
- [ ] **Files:** `CutDeckBridge.cpp`, `ProbeHost.cpp`, `README.md`, `cutdeck/commands/native.py`.
- [ ] **One change:** verbs for `HasComponent`, `GetComponentName`, the component parameter
  get/set and bypass, `GetChannelMeterValues`, `GetAutomationMode` and `SetAutomationMode`, and
  `ComponentParameterTouched`.
- [ ] **Live:** list a track's inserts on a scratch copy with one Parametric EQ. Set one band and
  read it back on the next tick. Sample meters at 10 Hz during 5 s of playback.
- [ ] **Perf:** meter samples per second delivered. Failing number: below 10 Hz.

## B12. `Navigate` and the rest of the transport actions

- [ ] **Depends on:** B3, B5.
- [ ] **One change:** expose `cmd.navigate` and prove `pause`, `goto_next`, `goto_previous` and the
  shuttle actions with `prove-native`. The transport read-back is `transport.get` plus the UXP
  playhead.

---

## Cut or deferred, and why

- **Phase 4 flagship workflows → follow-up issues.** The auto color grader, auto mixer, motion
  polish and zero-export QC gate are products. Each depends on B6, B7, B10 or B11, and each needs
  its own success metric (a grade match score, loudness targets, the user's own corrections). They
  do not belong in a transport epic. Proposed issues:
  1. Shot matcher on Transmit plus ColorGrade (after B7).
  2. Mix assistant on meters and automation (after B11).
  3. Visual QC gate on monitor toggles plus `read_frame` (after B9c).
  4. Workflow observer #131 on the event stream (after B10).
- **Persistent command connection.** The plugin already serves many lines per connection, so this
  is client-only. Latency is tick-bound (p50 10.35 ms), and the pipe has one instance, so a held
  connection would block every other client. B6 measures the pipe-open cost, and the change is
  adopted only if that cost is above 1 ms.
- **Keyframe interpolation setters** (`cmd.effectcontrols.interpolation.*`). No proven way exists
  to select a keyframe. Only `interpolation.delete` goes into B9 later.
- **Mask tracking, rendering, generative tools, history steps.** Denied (B2). Mask tracking would
  need an async job with cancel, never inside `Update()`, and that would be its own issue.
- **Marker suite.** It is blind to sequence markers on 27.0. Markers stay on UXP.
- **`breakouttomono`, `audiocategorization`, `graphicsinspector.*`, `titler.*`.** Denied until a
  read-back exists.

## What stays unproven

- Whether two `Update()` calls overlap. B5 measures it, and B10 depends on the answer.
- ColorGrade values on a graded clip (B7's live box).
- How many undo steps one batch makes. Measuring it needs Undo, and Undo needs the operator's OK.
- Whether `open_sequence` sends input. It changed `GetLastInputInfo` in probe b2 but not the
  foreground.
- Whether monitor toggles act without Program Monitor focus (B9c).
- Whether `ParameterValueChanged`, ColorGrade, `AppModeChanged` and marker callbacks ever fire on
  27.0.
- What a long-running command does inside `Update()`. It is denied, not tested.
