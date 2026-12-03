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
