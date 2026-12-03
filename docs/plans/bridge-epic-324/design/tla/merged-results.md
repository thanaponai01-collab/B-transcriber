# TLA+ model of the merged design (S1 + B10)

Goal: CutDeck Bridge v0.2 must never crash or freeze Premiere. [Merged.tla](Merged.tla) models the
design that will be built. That covers the lifetime fixes in PLAN.md S1 and the event stream in B10,
which is the "Merged design" in [../events-judge.md](../events-judge.md). Each break below is a path
the model checker found. None was reproduced live.

To rerun everything, use `sh run-all.sh <new folder>`. The results are in [runs3/](runs3/), with
the log in `runs3/run-all.log`. The 14 older runs print the same break and hold lines as in runs2
(each report.md was diffed).

## What is modelled

These threads run in every interleaving, one step per shared read or write, with seq_cst atomics:
- **Two callbacks.** Each one runs `inflight++`, reads `accepting`, copies the string into a local
  buffer, claims a ring index, then publishes the slot and runs `inflight--`. When the ring is
  full it drops the event and counts the drop. Its string call can also never return.
- **The sender.** It reads published slots in index order and stops at the first slot that is
  claimed but not yet published. It stamps `seq + 1 + dropped.exchange(0)`, writes to at most one
  client and kicks a stalled client. It is the only thread that listens again. With no client
  connected it still drains the ring.
- **Two Update calls,** overlapping or one after the other, and the command pipe thread with
  S1's F1 and F2. A verb can also never return. Only Update takes a slot reference. The pipe
  thread and the sender hold none, and are safe by order: `stop()` joins both before the slot
  clears.
- **Lifetime.** `start()` can fail. Disconnect runs `stop()`, then Shutdown releases the string
  suite unless the fence expired. The last holder frees the bridge.

Configs: `events` runs 2 callbacks, a ring of 2, 3 events and 2 connections. `ticks` runs 2
Updates (overlap on and off), 1 callback and a ring of 1. `planned` is the design as written.
`fixed` adds `HostFence`.

## Rules

| Rule | Planned | Fixed |
|---|---|---|
| A callback never blocks | HOLD (by construction: no callback step waits) | HOLD |
| No seq twice per connection | HOLD | HOLD |
| Seq in order | HOLD | HOLD |
| Every gap the client sees is a reported drop | HOLD | HOLD |
| No use of the bridge after free, and no host-suite release under a running verb | **BREAK (15)** | HOLD |
| No string-suite call after release | **BREAK (18)** | HOLD |
| Disconnect always returns | HOLD | HOLD |
| The pipe thread always ends | HOLD | HOLD |
| Extra: a gap never comes before an older event | **BREAK (16)** | HOLD with `FoldWhenEmpty` |

The fixed runs are complete: 2.39M states (events), 399k (ticks, overlap) and 312k (ticks,
serial). After a first break the tool caps each rerun at 100k states. So a HOLD that a broken run
prints is not evidence. The planned-design HOLDs above come from the `merged-planned-*-rest`
configs, which drop the two broken rules and run to completion: 2.13M, 372k and 286k states.

## Breaks in the planned design

1. **The host is released under a running command (S1).** Update starts a command, and the pipe
   thread's deadline passes (F2 answers `still_running`). Disconnect then clears the fence, stops
   and joins the sender and the pipe thread, and releases the host suites while the verb is still
   inside the host. The same path continues to Shutdown, which releases the string suite. The
   verb's own `SdkString` calls then reach the freed suite. F2 is what lets the join finish before
   the verb returns.
   **Fix (`HostFence`):** `tick()` raises a seq_cst ticks-in-flight count (S1's overlap counter)
   and returns at once when `stopping` is set. After joining the pipe thread, `stop()` waits a
   bounded time for that count to reach 0. On timeout it skips `host.release()` and sets
   `fenceExpired`, so Shutdown keeps the string suite as well. The destructor still never blocks or
   calls the SDK. With a verb that never returns, Disconnect still returns, and the suites leak.
2. **A drop is reported before events that are older than it (B10).** Event 1 is published and
   event 2 is claimed. Event 3 is dropped because the ring is full. The sender then stamps event 1
   with the drop folded in. The client re-reads at the gap, then applies event 2, which is older
   than the re-read. If event 2 is an edge such as mute, the client's cache stays wrong.
   **Fix (`FoldWhenEmpty`):** stamp `seq + 1` for each event. Once a drain finds the ring empty,
   run `d = dropped.exchange(0)`. If nothing has been claimed past the read index, send a gap
   message with `seq += d`. Otherwise run `dropped += d`. This is above the kickoff's bar, so it is
   checked in its own config.

## Mutants (each on the fixed design)

| Mutant | Breaks | Path |
|---|---|---|
| `accepting` set before the sender runs | No string call after release | 5 steps: start fails after setting `accepting`, a callback is accepted, Shutdown releases strings, the callback copies |
| Copy outside the fence | No string call after release | 4 steps |
| Strings released despite `fenceExpired` | No string call after release | 16 steps |
| Unbounded fence wait | Disconnect always returns | 6 steps: a callback is stuck in the host string call |
| Seq stamped by producers | Gaps reported (14 steps); seq in order (18 steps, `-order` config) | |
| Extra: no deadline (undoes F2) | Pipe thread ends (8); Disconnect returns (13) | |
| Extra: free when the slot is cleared (undoes F1) | No use after free (14) | |

The accept-early mutant breaks only through a failed `start()`. The model has no reconnect.

## What the model leaves out

- **Restart.** The model has no Connect after Disconnect. A restart would raise these questions:
  - Events left in the static ring from the previous run.
  - A callback still stuck from an expired fence that publishes into the new epoch.
  - What accept-early does on a successful restart.
- **DLL unload with a callback still stuck in the host after the fence expired.** Its code goes
  away under it, and no fence can prevent that. Only pinning the module could.
- **Shutdown without a prior Disconnect.** The model assumes it runs the same `stop()` path.
- **Hardware and ring details:**
  - Memory orders weaker than seq_cst.
  - Ring wrap-around: indices are absolute.
  - Coalescing of `transport.time` events.
- **Client and pipe details:**
  - The cached state in `hello`.
  - The `busy` reply to a second client.
  - Partial pipe writes.
- **Host SDK thread safety.**
- **The string copy is modelled before the claim.** If the copy happens between claim and publish
  and gets stuck, it blocks the reader for good.

## The built design (PR #332)

[Built.tla](Built.tla) models `fix/bridge-lifetime` at `a5c360fd`. It is its own module, not a variant of
Merged.tla. The build has no event stream, and it needs state per bridge: Connect runs again after
Disconnect, more than one request arrives, and a client may stream bytes with no newline forever.
Adding that to Merged would rewrite every variant there. The bodies of the rules are copied from
Merged. `NoStringAfterRelease` is stricter here, because a verb still inside the host counts as a
string call. Each config has 2 overlapping Updates (or serial ones), 2 connects in sequence and 2
requests. Liveness runs under `FairSpec`, which is fair to the plugin's own threads only. The host's
Update calls, a verb that hangs, the client, Connect and Shutdown get no fairness. The results are in
[runs4/](runs4/), with the log in `runs4/run-built.log`.

| Rule | Built, overlap (546,943 states) | Built, serial (195,442) |
|---|---|---|
| No use after free, and no host release under a verb of that bridge | HOLD | HOLD |
| No string call after release | HOLD | HOLD |
| Disconnect returns (`DisconnectEnds`, liveness) | HOLD | HOLD |
| The pipe thread's wait ends (`PipeWaitEnds`, liveness) | HOLD | HOLD |
| One verb in the host | HOLD | HOLD |
| A tick never waits: no tick step blocks, and a tick that read `queued` false never locks | HOLD | HOLD |
| Extra: the queue never holds a job while `queued` is false | HOLD | HOLD |

`TickNeverBlocks` holds by construction, because lock sections are single steps and no lock holder
blocks inside one. `EmptyTickLockFree` is the half of that rule that a mutant can break.

### Mutants of the built design

Each mutant config is `built-overlap.cfg` with only `Mut` changed.

| Mutant (safeguard removed) | Result | Shortest path |
|---|---|---|
| `NoVerbInHost` (line 663) | **One verb in host breaks** (25 steps) | Update 1 runs request 1 and the verb stays in the host. The pipe deadline answers `still_running`. Request 2 arrives, and Update 2 runs it beside the first verb. |
| `FlagPerBridge` (`verbInHost` per bridge, not per process) | **One verb in host breaks** (33 steps) | Bridge 1's verb outlives the 1 s fence and Disconnect returns. Connect makes bridge 2, a request arrives, and bridge 2's Update runs it beside the stuck verb. |
| `NoStopCheck` (line 776) | **Disconnect returns breaks** (15 steps + loop) | `stopping` is set, then the client keeps sending bytes with no newline. Each read completes at once and never sees the stop event, so `stop()` stays in `worker.join()`. |
| `NoQueuedCheck` (line 662, `!queued`) | **A tick never waits breaks** (9 steps) | An Update with an empty queue takes the mutex. |
| `QueuedAfterUnlock` (`queued = false` moved after the unlock at line 670) | Breaks only the extra rule (18 steps). The 5 rules HOLD in a complete run (`-rest`, 616,121 states) | Update takes the queue. Request 2 is queued with `queued = true`, then the Update clears the flag. Request 2 is never run, and the client gets `timeout`. Nothing unsafe happens; the request is lost. |
| `CountAfterRead` (`++ticksIn` after the reads at line 662) | **Breaks nothing** (complete, 270,838 states) | `stop()` joins the pipe thread and then clears the queue (lines 632, 638-642) before the fence. A tick that counts itself late can only swap out an empty queue, so it makes no host call. In this model the line 657 ordering is not needed. It stays useful if anything else can queue work after the clear. |
| `FreeAfterStop` (undo the leak) | **No use after free breaks** (11 steps) | Update loads `live`, then Disconnect clears it, stops and frees the bridge. The Update then runs `++ticksIn` on the freed bridge. The ~368 B leak per Connect is what prevents this. |

Code comment vs code: lines 54-55 say that after an expired fence no host suite is released
again. Line 649 still releases the next bridge's own suites when that bridge's fence succeeds. That
is safe only if PICA counts each `AcquireSuite` (each `Host` acquires its own, lines 156-180). The
model assumes it does (`hostGone` is per bridge), and that has not been proved live.

### Each step and its code line (`a5c360fd`, tools/native-cutdeck/CutDeckBridge.cpp)

| Built.tla step | Code |
|---|---|
| NextConnect, StartSpawns | `connect()` 837-845; `start()` 605-616 (`host.attach`, pipe, `worker` thread at 614) |
| StartFails | 847 (`bridge->stop()` on a bridge never published) |
| Publish | 848-849 (`live.store`) |
| ClearSlot | `end()` 832-833 |
| Halt | `stop()` 627-628 (`stopping = true` under the mutex), 630-631 |
| JoinPipe | 632 |
| ClearQueue | 638-642 |
| FenceDone, FenceTimesOut | 643-650 |
| Shutdown | 917, 920 (strings kept if `fenceExpired`) |
| PipeTop | 776 (`if (stopping) return false`), 779 (`ReadFile`) |
| ReadStopped | 780-781, `finish()` 716 |
| ClientBytes | 783, back to 757 |
| ClientLine | 758-764 |
| Answer | 800-804 (refuse if stopping, `queue.push_back`, `queued = true`) |
| WaitEnds | 805-815 (`wait_for`, Pending to Expired by CAS, `busy` / `timeout` / `still_running`) |
| Reply | 764 (`write`), 765 |
| UpdateEnters | `update()` 862-864 (`live.load`, null check) |
| Count | 659 (`++ticksIn`) |
| ReadStopping, ReadQueued | 662 |
| Flag | 663 (`verbInHost.exchange(true)`) |
| Swap | 666-670 |
| Loop | 671-672 (claim Pending to Running) |
| VerbReturns, VerbHangs | 673 (`run` calls the verb) |
| Mark | 674-679 |
| Lower | 664, 691 (`~Lower`) |
| Leave | 660, 687 (`~Leave`) |

The built model leaves out client disconnects and reconnects on one bridge, `DeletePluginInstance`
(which runs the same `end()`), DLL unload, and memory orders weaker than seq_cst.
