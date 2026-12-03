# Grounding for the issue 324 plan: measured facts only

Premiere Pro 27.0.0.88, Windows 11, 2026-12-03. Evidence paths are under `docs/plans/bridge-epic-324/evidence/`.

## Bridge v0.1 today (tools/native-cutdeck/CutDeckBridge.cpp, cutdeck/native_bridge.py)
- One client per call: open the named pipe `\\.\pipe\CutDeckNative`, write one JSON line, read one reply, close. The pipe has 1 instance. All verbs are flat `{id, verb, args, timeout_ms}`.
- The pipe thread parses the request and queues a Job. `Update()` (the host tick) runs the queued jobs. Each job is Pending, then Running, then Done, or Pending, then Expired, through compare-exchange.
- The plugin-side callback suites are stubs that do nothing (`ignore`), lines 834 to 843.
- `cmd.run` scans the whole command table (1,486 rows) for each call. It refuses a command through a word deny list (`neverRun`).

## Probe results
- **a. Suite3 + ColorGrade (probe_a.json, probe-lifecycle-5116.jsonl).** A build that registers `ControlSurfaceSuite` 3 loads. The host gives a ColorGrade ref (error 0). The Adjust operation lists 19 float parameters (ids such as `ColorGrade.ColorContrast.Contrast`). On an ungraded clip the active operation is Unknown, and the zone reads return kSPBadParameterError. No value was read or written on a graded clip.
- **b. Panel focus (probe_b2.json).** With Premiere in the background, `cmd.run global uif.window.<Panel>` moves Premiere's focused child HWND to that panel in 4 to 14 ms. The OS foreground window does not change. Add Edit to All Tracks cut only after Timelines focus (Program 1 to 1, Timelines 1 to 2, Effect Controls 2 to 2, Timelines 2 to 3).
  - The bare `uif.window.Timelines` switched the active sequence when a timeline already had focus (probe_b.json).
  - `uif.window.Timelines.0.0` and `uif.window.Program Monitors.0.0` did not move focus. `Color Controls.0.0` opened a floating panel window.
  - `open_sequence` (UXP) changed GetLastInputInfo.
- **c. Batch (probe_c.json).** A test `batch` verb ran N verbs in one `Update()`.
  - Speed: 50 no-op verbs took 15.6 ms in one batch, against 520 ms as single calls (0.2 ms of that inside the tick). 15 Lumetri deltas took 11.8 ms, and the inverse batch restored all 15 exactly.
  - **Not atomic.** A host error mid-batch (sdk_error 1348563565) leaves the earlier writes applied. With stop_on_error, 3 of 4 faders stayed changed.
  - A read in the same tick does not see a mixer write. It is visible on the next tick.
  - `cmd.run` costs 2 to 5 ms inside the tick because of the table scan.
  - The idle tick is p50 10.35 ms, p95 11.30 ms (953 samples). That explains the old "10.45 ms median" as one tick wait.
- **d. Callbacks (probe_d.json, probe_d_threads.txt).**
  - **Update() runs on a thread pool.** It ran on 4 distinct threads at idle and 12 during playback. Premiere's UI thread is 42984.
  - Callbacks seen:
    - Transport `SetTimeDisplay`: about 1 per frame during playback, on 9 different threads.
    - Transport `SetPlayState`, `SetStopState` and `SetRecordState`: on the UI thread.
    - Mixer `ChannelConfigChanged`, `SetChannelCount` and `SelectionChanged`: on the UI thread. `SetChannelState`, `SetAutomationMode` and `SetComponentParameter`: on another thread (16492).
    - Lumetri `ModeChanged` and `AllChanged`: on the UI thread, on selection change and on each delta. No `ParameterValueChanged` was seen.
    - Plugin `Suspend` and `Resume`.
  - Not seen: ColorGrade callbacks, `AppModeChanged`, marker callbacks.
  - The plugin's own mixer mute and unmute and panel focus changes fired no callback.
  - **Unproven:** whether two Update() calls ever overlap. The minimum gap seen is 7.2 ms.

## Guardrails (why)
- `ExecuteCommand` returns 0 even when nothing happened, and it follows panel focus. So every command needs a read-back. Observed (PREMIERE_FACTS:108, 438).
- Never send Undo without a read-back that confirms a change. Within one project this was observed. Across open projects it is inferred (FACTS:432, 444).
- The dialog and quit deny list is a precaution: no hang was ever observed. An offline audit (deny-audit.txt) shows that v0.1's rule lets through `cmd.project.wingtip.closeproject`, `cmd.file.save` and `saveall`, `cmd.history.clearhistory`, the render commands (`cmd.sequence.preview*`), mask tracking (`cmd.track.bidirectional`), `cmd.tools.24genextend` (Generative Extend, which spends Adobe credits) and dialog ids whose names lack "...".
- The marker suite does not see sequence markers (observed). There is no absolute seek (from the headers).

## Constraints
- There is one live Premiere, shared by sessions. Live work runs one step at a time.
- Never use Premiere's AI Assistant or credit-spending generative features.
- No new third-party dependency without proof that it is needed.
