# CutDeck Bridge

CutDeck Bridge is a Premiere Pro Control Surface plugin (`CutDeckBridge.acsrf`). It serves the
host's command, mixer, Lumetri, transport and marker suites as JSON lines over a local named pipe.
The Python client is `cutdeck/native_bridge.py`.

The bridge passed its [Live gate](#live-gate) on Premiere 27.0 on 2026-12-03 (`docs/PREMIERE_FACTS.md`,
the "Bridge ..." rows). The marker suite is the exception: it saw no sequence markers. Agents reach the
bridge through the `native_*` commands (`python pp.py help native_command`).

## How a request runs

1. A client opens `\\.\pipe\CutDeckNative`, writes one request line and reads one reply line.
2. The plugin's pipe thread parses the line and checks the verb and argument names.
3. The pipe thread queues the request and waits.
4. Premiere calls the plugin's `Update` on its host tick. `Update` runs every queued request.
5. The pipe thread writes the reply.

Every SDK call happens inside `Update`. The pipe thread never calls the SDK.

A request is `pending`, then `running`, then `done`. If no tick runs it before its timeout, the
pipe thread moves it from `pending` to `expired` and answers `timeout`. Each move is one atomic
compare-exchange, so an expired request never runs later.

`Disconnect`, `DeletePluginInstance` and `Shutdown` stop the bridge. They wake a waiting request,
which answers `shutting_down`. Then they cancel pipe I/O, join the pipe thread and release every
host suite.

The pipe serves one client at a time. It uses `FILE_FLAG_FIRST_PIPE_INSTANCE` and
`PIPE_REJECT_REMOTE_CLIENTS`. Set `CUTDECK_NATIVE_PIPE` to use another pipe name. The plugin reads
it at `Startup` and the client reads it on each call.

## Protocol

Request, one line of UTF-8 JSON:

```json
{"id":"7","verb":"mixer.set","args":{"channel":12,"mute":true},"timeout_ms":2000}
```

- `id` and `verb` are strings and are required.
- `args` is optional. It is a flat object. Each value is a string, an integer, a number or a
  boolean.
- `timeout_ms` is optional. The default is 2000. A value above 30000 is clamped to 30000, and a
  value below 1 is refused.
- The parser refuses anything else: nested values, `null`, unknown or repeated keys, and trailing
  bytes. A line longer than 65536 bytes is refused, and the connection stays open.

Reply, one line:

```json
{"id":"7","ok":true,"result":{"id":12,"mute":true}}
{"id":"7","ok":false,"error":{"code":"sdk_error","sdk":1348563565,"message":"SetChannelState failed"}}
```

`id` is `null` when the parser failed before it read an `id`. `sdk` is the host's `SPErr` when the
host refused, and `null` otherwise.

| Code | Meaning |
|---|---|
| `bad_request` | The line, an argument name, an argument type or a value range is wrong. |
| `unknown_verb` | No verb has that name. |
| `unavailable` | The host suite for that family was not acquired. The client also uses it when the pipe is absent. |
| `not_found` | `cmd.run` names a context and command pair that is not in the host's command table. |
| `denied` | `cmd.run` names a command that is never run (see below). |
| `sdk_error` | A host function returned an error. `sdk` has the code. |
| `timeout` | No host tick ran the request in time. It will not run later. |
| `shutting_down` | The plugin disconnected before the request ran. |
| `internal` | A handler threw an unexpected C++ exception. |
| `busy` | Client only: another client held the pipe for the whole timeout. The menu route does not take over. |
| `lost` | Client only: the pipe closed after the request was written, or no reply came within the timeout plus 1 s. The request may have run, so the menu route does not take over: read the result back. |

From Python:

```python
from cutdeck import native_bridge
native_bridge.call("mixer.set", channel=12, mute=True)    # {'status': 'dispatched', 'id': 12, 'mute': True}
native_bridge.call("cmd.list", offset=0, limit=200)
```

`call` raises `NativeBridgeError(code, sdk, message)` on any error reply.

## Verbs

| Verb | Arguments | Result | Host functions |
|---|---|---|---|
| `host.info` | none | plugin, version, pipe, `hostSuiteVersion`, `appMode` (`null` below HostSuite 3), and which suites were acquired | `GetAppMode` |
| `cmd.list` | `offset` (0), `limit` (200, at most 500) | `total` and rows of `contextID`, `contextName`, `commandID`, `commandName`. A row the host refused has `sdk` instead. | `GetCommandCount`, `GetCommand` |
| `cmd.run` | `context`, `command` | `"status":"dispatched"` and the command name | `GetCommand` to find the pair, then `ExecuteCommand` |
| `mixer.list` | none | `clipMixerMode`, `master`, `selected`, and channels with `index`, `id`, `name`, `flags` | `GetClipMixerMode`, `GetChannelCount`, `GetMasterChannelID`, `GetSelectedChannelID`, `GetChannelIDForIndex`, `GetChannelFlags`, `GetChannelName` |
| `mixer.get` | `channel` (an ID) | `name`, `flags`, `fader` in dB, and `mute`, `solo`, `record`. A state the channel's flags lack is `null`. | `GetChannelFlags`, `GetChannelName`, `GetChannelFaderValue`, `GetChannelState` |
| `mixer.set` | exactly one of `clip_mixer_mode` (bool), `offset` (int), `select` (a channel ID), or `channel` with one of `mute`, `solo`, `record` (bool) or `fader` (dB) | `status: "dispatched"` and the value asked for. Premiere applies it on a later tick (a getter in the same tick returned the old value, live 2026-12-03), so read it back with `mixer.get`. | `SetClipMixerMode`, `AddChannelOffset`, `SetSelectedChannelID`, `SetChannelState`, `SetChannelFaderValue` |
| `lumetri.list` | none | parameters with `id`, `name`, `min`, `max`; menus with `id`, `name` | `GetParameterCount`, `GetParameter`, `GetMenuCount`, `GetMenu` |
| `lumetri.get` | `parameter` or `menu` (an ID) | `value`: a number for a parameter, a string for a menu | `GetParameterValue`, `GetMenuValue` |
| `lumetri.set` | `parameter` with `delta` (number), `menu` with `delta` (int), or `mode` (int) | the new value or mode | `ChangeParameterValue`, `ChangeMenuValue`, `SetMode` |
| `lumetri.reset` | `parameter` or `menu` | the value after the reset | `ResetParameter`, `ResetMenu` |
| `transport.get` | none | `play`, `stop`, `record`, `solo`, `timeDisplayMode`, `time` | `Get*State`, `GetTimeDisplayString` |
| `transport.do` | `action`; for `jog` also `ticks`, `ticks_per_revolution` and optional `shuttle` | `"status":"dispatched"` | `play`, `stop`, `pause`, `record`, `toggle_cycle`, `goto_start`, `goto_previous`, `goto_next`, `shuttle_left`, `shuttle_stop`, `shuttle_right`, `rewind_begin`, `rewind_end`, `forward_begin`, `forward_end`, `jog` (`JogDial`) |
| `marker.list` | none | markers with `index` and `name` | `GetMarkerCount`, `GetMarkerName` |
| `marker.goto` | `index` | `"status":"dispatched"` | `GotoMarker` |

`cmd.run` never runs a command whose ID or name matches the classes that `cutdeck/menu.py` never
runs: a name ending in `...` or `…` (a dialog), and quit, exit, close, open, new, import, export,
save as, save a copy, revert and help. A modal dialog opened on the host tick can hang Premiere.
The command table has no menu path, so the rule matches whole words in both the ID and the name.
It errs wide: it also refuses "Close Gap" and "New Bin". Offline checks cannot show that it catches
every dialog command in the real 27.0 table. The first Live gate step checks that.

## What the headers cannot do

The verbs follow the 27.0 SDK headers under
`Examples/Headers/adobesdk/controlsurface/host/`. The headers set these limits:

- **Markers.** The marker suite has count, name and go-to only. It cannot add, remove or edit a
  marker, and it gives no marker time.
- **Seek.** The transport suite has no absolute seek. It has play, stop, pause, record, go to start,
  previous and next, shuttle and jog. It reads the playhead only as `GetTimeDisplayString`.
- **Lumetri.** The Lumetri suite has no absolute setter. `lumetri.set` changes a parameter or menu
  by a delta. Lumetri acts on the clip that Premiere's Lumetri panel shows. No call names a clip.
- **Mixer.** The mixer acts on the track mixer, or on the clip mixer after
  `clip_mixer_mode: true`. Channels are Premiere's current channels. No call names a clip or a
  track by CutDeck ID.
- **Commands.** `ExecuteCommand` follows panel focus and returns 0 even when nothing happened
  (PREMIERE_FACTS, 2026-10-16). So `cmd.run` answers `dispatched`, never `done`. Read the result
  back through another route.
- **Not exposed.** The command suite's `Navigate` and the mixer's component, meter, pan and
  automation calls have no verb yet. ColorGrade (`ControlSurfaceHostColorGradeSuite.h`) is left
  out. The plugin offers no ColorGrade ref.

The plugin registers no-op plugin-side command, transport, mixer, marker and Lumetri suites, and
`ControlSurfaceSuite` returns a real ref for each. Live, `GetCommandRef` failed until the plugin
registered its own command suite, and the transport ref needed the plugin transport suite. The
mixer suite reports `GetMaxChannelStripCount` as `Indeterminate`, which the header defines as
"channel strips are not exposed by the plug-in". The SDK sample returns `kSPUnimplementedError`
there. `GetControlSurfaceFlags` returns `CanDisplayUnicode`. The plugin takes HostSuite 3 when the
host offers it, and falls back to 2 and then 1. `GetLumetriRef` needs version 2 and `GetAppMode`
needs version 3.

## Build and verify

You need the Premiere Pro C++ SDK, Visual Studio 2022 C++ Build Tools (v143) and Windows SDK
10.0.26100. The SDK stays local in `files/`. Never commit SDK files or built binaries.

From the repository root:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File tools/native-cutdeck/verify.ps1 -SdkRoot "<path>\Premiere Pro 27.0 C++ SDK"
python -m pytest tests/test_native_bridge.py -v
```

`-SdkRoot` is optional in the main checkout, where `build.ps1` finds the newest SDK under
`files/`. A worktree has no `files/`, so pass the main checkout's SDK path there.

`verify.ps1` builds `output/native-cutdeck/CutDeckBridge.acsrf` and
`CutDeckBridgeHarness.exe`, then runs the harness. The harness loads the real plugin DLL against a
synthetic host that fakes all five host suites. It drives the plugin over the real pipe, under a
unique `CUTDECK_NATIVE_PIPE` name, with `TMP` pointed at `output/native-cutdeck/harness-temp`.
It checks:

- every verb and every transport action, each against the fake host call it made;
- the `cmd.run` deny list, `not_found`, `bad_request` cases, `unknown_verb`, and SDK error codes
  passed through;
- a timeout with no ticks, and that the expired request does not run when ticks resume;
- `Disconnect` with an idle client, then a reconnect on the same pipe name;
- `Disconnect`, `DeletePluginInstance` and `Shutdown` while a request waits;
- HostSuite 1 only, a failed mixer ref, a failed host suite, a pipe name already in use, and a
  failed `Startup`;
- that every SDK call ran on the host thread, and that every suite and string was released.

The transcript is saved to `output/native-cutdeck/harness-proof.txt`.

`tests/test_native_bridge.py` starts the harness in serve mode and calls it through
`cutdeck/native_bridge.py`. Serve mode ticks every 10 ms. It stops when its stdin closes, on
Ctrl+C, or after the given number of seconds. The tests skip when the harness is not built.

The host is synthetic. Passing these checks says nothing about real Premiere behavior.

## Install and uninstall

Installing needs administrator rights. Never overwrite another plugin. If the earlier spike's
`CutDeckCutterProbe.acsrf` is still installed, remove it by its own receipt first.

To install, run from the repository root in an administrator PowerShell:

```powershell
$target = 'C:\Program Files\Adobe\Common\Plug-ins\ControlSurface\CutDeckBridge.acsrf'
if (Test-Path -LiteralPath $target) { throw "$target exists; never overwrite it" }
Copy-Item output\native-cutdeck\CutDeckBridge.acsrf $target
Get-FileHash -LiteralPath $target -Algorithm SHA256 | Select-Object Hash, Path | ConvertTo-Json |
  Set-Content output\native-cutdeck\install-receipt.json
```

Then save your work, restart Premiere, and choose **Edit > Preferences > Control Surface > Add >
CutDeck Bridge**.

To uninstall:

1. Remove the **CutDeck Bridge** entry under **Edit > Preferences > Control Surface**.
2. Close Premiere.
3. In an administrator PowerShell, delete the file only if its hash matches the receipt:

```powershell
$receipt = Get-Content output\native-cutdeck\install-receipt.json | ConvertFrom-Json
if ((Get-FileHash -LiteralPath $receipt.Path -Algorithm SHA256).Hash -eq $receipt.Hash) { Remove-Item -LiteralPath $receipt.Path }
```

## Live gate

PR 2 proves the bridge in real Premiere 27.0. Run each step on a scratch or copied project, with
the `verify-cutdeck` skill, and keep the evidence under `output/native-cutdeck/live/`.

- [ ] Install with a receipt, restart Premiere, and add **CutDeck Bridge** in **Preferences >
  Control Surface**.
- [ ] Read `%TEMP%\CutDeckBridge\lifecycle-<pid>.jsonl`. The `acquire_host_suite` line holds the
  HostSuite version in its `error` field when the acquire succeeded. Record it. Every `*_ref`
  stage error must be 0.
- [ ] Provoke one host error that has a string out-parameter, such as `lumetri.get` with an unknown
  menu ID. Premiere must stay up. The plugin skips disposing a string the host never filled.
- [ ] `host.info`: every suite is `true`. Record `appMode`.
- [ ] Page `cmd.list` through the whole table and save it. Record the 27.0 IDs of Add Edit, Add
  Edit to All Tracks, Undo and Redo.
- [ ] Before any `cmd.run`, check how the saved table names dialog commands, and quit, close,
  open, import, export and save-as commands. Confirm the deny rule refuses every one. Widen it if
  one passes.
- [ ] Put another app in front. Record the foreground window and `GetLastInputInfo`. Run Add Edit
  with `cmd.run`, read the cut back through UXP, then run Undo and read the sequence back. The
  foreground window and the last-input time must not change. Record which Premiere panel had
  focus.
- [ ] `mixer.list` on a known sequence. Check the channel count against its audio tracks. This
  also tests the `Indeterminate` strip count.
- [ ] `mixer.set` mute on one track, read it back with `mixer.get` and in Premiere, then unmute.
- [ ] Select a clip with a Lumetri effect. Run `lumetri.list`, `lumetri.get`, a small
  `lumetri.set` delta and `lumetri.reset`. Read each value back in the Lumetri panel. Note whether
  each change is one undo step.
- [ ] `transport.get` against the UXP playhead. Run `transport.do` with `play`, `stop`,
  `goto_next` and `jog`. Run `marker.list` against the UXP markers, then `marker.goto`.
- [ ] Latency: time 200 `host.info` calls with random gaps. Report the median and p95. The
  median is about half of Premiere's `Update` interval, which is unknown. The synthetic host at a
  10.6 ms tick gave a 5.6 to 6.1 ms median.
- [ ] Quit Premiere with a client attached. Premiere must not hang, and the lifecycle log must
  show `disconnect` or `shutdown`.
- [ ] Add a `docs/PREMIERE_FACTS.md` row for each verb family, and a "Route proof per command"
  LIVE row before any command uses this route. Update the route row and the "Control by task"
  rows in `docs/PREMIERE_CONTROL_MAP.md`.

## SDK sources used

- `Examples/Headers/adobesdk/controlsurface/host/`: `ControlSurfaceHostSuite.h`, `...CommandSuite.h`,
  `...MixerSuite.h`, `...LumetriSuite.h`, `...TransportSuite.h`, `...MarkerSuite.h`
- `Examples/Headers/adobesdk/controlsurface/plugin/`: `ControlSurfacePluginSuite.h`,
  `ControlSurfaceSuite.h`, `ControlSurfaceCommandSuite.h`, `...TransportSuite.h`,
  `...MixerSuite.h`, `...MarkerSuite.h`, `...LumetriSuite.h`
- `Examples/Headers/adobesdk/controlsurface/ControlSurfaceTypes.h`, `AdobesdkStringSuite.h`,
  `SPBasic.h`, `SPSuites.h`
- `Examples/Projects/ControlSurface/` for build settings, suite registration and versions

Only declarations are used, through includes.
