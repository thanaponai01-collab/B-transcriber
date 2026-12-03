# TLA+ models: command job path and event ring

Specs and results are in [tla/](tla/). To rerun them, use `sh tla/run-all.sh <new folder>`, which
needs `node` and the pstack statechart script. It runs 7 checks and 7 mutants. Each mutant undoes one
fix, and each one breaks its rule again.

Each break below is a path found by the model checker. None was reproduced live. The command-job
breaks were checked against `tools/native-cutdeck/CutDeckBridge.cpp` by reading the code:
- the `wake.wait` after a failed expire claim waits only for `Done`, with no deadline and no
  `stopping` check;
- `disconnect()` calls `bridge.reset()` while `update()` reads `instance->bridge` with no
  synchronisation.

## Command job (`CommandJob.tla`, today's code is `Fixed=FALSE`)

Turning `Overlap` on or off gives the same verdicts.

| Rule | Today | Fixed |
|---|---|---|
| An expired job never runs | HOLD | HOLD |
| The waiting pipe thread always ends | BREAK (6 steps) | HOLD |
| Disconnect always returns | BREAK (7 steps) | HOLD |
| No use of the host or bridge after free | BREAK (6 steps) | HOLD |

- **The pipe thread waits forever.** A request is queued, Update claims it, and the verb blocks. The
  deadline passes, and the Pending→Expired claim fails. The thread then falls into a wait with no
  deadline. If Premiere calls Disconnect next, `worker.join()` hangs and Premiere freezes.
  **Fix F2:** no wait without a deadline. A job still running at the deadline answers
  `still_running`, and the caller reads back.
- **Use after free.** Update passes the `instance->bridge` check. Disconnect then resets the bridge,
  joins the pipe thread and frees the bridge. Update then locks a freed mutex.
  **Fix F1:** every thread that enters takes a reference with one atomic `shared_ptr` load, and the
  last holder frees. The reference slot must outlive `deleteInstance`, so it goes in static storage.
  The destructor may run on a callback thread, so it must never join, block or call the SDK.

## Event ring (`EventRing.tla`)

The model covers 2 writers, a ring of 2, 3 events, 3 connections and shutdown.

| Rule | Draft | Fixed |
|---|---|---|
| A callback never blocks | BREAK (8) | HOLD |
| No seq twice in one connection | BREAK (12) | HOLD |
| No seq out of order | BREAK (11) | HOLD |
| Every gap is reported as dropped | BREAK (9) | HOLD |
| No use after free | BREAK (6) | HOLD |

The fixes:
- **D1:** copy under the lock, release it, then write to the pipe.
- **D2:** a seq is taken and appended in one step.
- **D3:** report a drop before any event past the cursor.
- **D4:** the reference rule of F1.
- **D5:** only the sender thread disconnects and re-listens, and only when it holds no batch.

## Gap between the model and the chosen design

The ring model checks a ring with a lock, in which writers take the seq. The merged design in
[events-judge.md](events-judge.md) differs in two ways:
- it uses a lock-free queue;
- the sender thread stamps the seq after draining, which makes D2 hold by construction.

So D1, D3, D4 and D5 carry over, and D2 changes form. **Before B10's C++ is written, the model is
redone for the merged design** (lock-free slots, sender-stamped seq, a 1 s bounded fence). It must
hold the same five rules.

## Not modelled

- Host SDK thread safety.
- Partial pipe writes.
- Memory ordering. The design calls for sequentially consistent atomics, but the model does not
  check that.
- Two verbs inside the host at once.
- The unguarded `updated` flag in `tick()`.
