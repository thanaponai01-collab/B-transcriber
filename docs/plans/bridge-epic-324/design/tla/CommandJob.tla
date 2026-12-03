---- MODULE CommandJob ----
\* The command path of tools/native-cutdeck/CutDeckBridge.cpp (lines 577-798) for one request,
\* and the v0.2 fix. Fixed = FALSE mirrors the code today, one step per shared read or write,
\* with the source line on each action. Fixed = TRUE is the proposed design:
\*   F1. Every thread that enters the bridge from the host (Update, and in v0.2 each callback)
\*       takes a reference with one atomic load of a shared_ptr. Disconnect drops the
\*       instance's reference; the last holder frees. So Update never uses a freed bridge.
\*   F2. The pipe thread never waits without a deadline. A job still Running at the deadline
\*       answers "still_running" (the caller reads back); the tick writes into the job, which
\*       the shared_ptr keeps alive.
EXTENDS Naturals

CONSTANTS Fixed,      \* FALSE: the code today. TRUE: the v0.2 design.
          Overlap,    \* TRUE: two Update() calls can run at once (unproven, so check both).
          Ticks,      \* host threads that call Update(), such as {1, 2}
          MaxUpdates  \* Update() calls the host makes in all

VARIABLES pipe,       \* pipe thread: idle, waiting, waitingNoDeadline, replied, exited
          answer,     \* what the client got: none, result, timeout, shutting_down, still_running
          job,        \* none, Pending, Running, Done, Expired
          queued,     \* the job sits in the bridge queue
          verb,       \* idle, running, hung, returned
          ran,        \* ghost: the verb started
          expiredEver, \* ghost: the job was ever Expired
          tick,       \* tick[t]: out, entered, claiming, inVerb, marking, notifying
          updates,    \* Update() calls made so far
          refs,       \* F1: references to the bridge held by running Update() calls
          shut,       \* Disconnect: live, joining, returned, gone
          stopping,   \* Bridge::stopping
          dropped,    \* instance->bridge is null
          hostGone,   \* host.release() ran
          bridgeGone, \* the Bridge object is deleted
          touchedFreed \* ghost: a thread used the host or the bridge after it was freed

vars == <<pipe, answer, job, queued, verb, ran, expiredEver, tick, updates, refs, shut, stopping, dropped,
          hostGone, bridgeGone, touchedFreed>>

TypeOK ==
    /\ pipe \in {"idle", "waiting", "waitingNoDeadline", "replied", "exited"}
    /\ answer \in {"none", "result", "timeout", "shutting_down", "still_running"}
    /\ job \in {"none", "Pending", "Running", "Done", "Expired"}
    /\ verb \in {"idle", "running", "hung", "returned"}
    /\ tick \in [Ticks -> {"out", "entered", "claiming", "inVerb", "marking", "notifying"}]
    /\ shut \in {"live", "joining", "returned", "gone"}
    /\ refs \in Nat /\ updates \in 0..MaxUpdates

Init ==
    /\ pipe = "idle" /\ answer = "none" /\ job = "none" /\ queued = FALSE
    /\ verb = "idle" /\ ran = FALSE /\ expiredEver = FALSE
    /\ tick = [t \in Ticks |-> "out"] /\ updates = 0 /\ refs = 0
    /\ shut = "live" /\ stopping = FALSE /\ dropped = FALSE
    /\ hostGone = FALSE /\ bridgeGone = FALSE /\ touchedFreed = FALSE

Leave(t) ==
    /\ tick' = [tick EXCEPT ![t] = "out"]
    /\ refs' = IF Fixed THEN refs - 1 ELSE refs

\* ---- the host's Update() thread ----

\* update(), 792-796: reads instance->bridge, then calls tick() through the raw pointer.
\* F1: one atomic shared_ptr load, which also takes a reference.
UpdateEnters(t) ==
    /\ tick[t] = "out" /\ updates < MaxUpdates
    /\ Overlap \/ \A u \in Ticks : tick[u] = "out"
    /\ updates' = updates + 1
    /\ IF dropped
         THEN UNCHANGED <<tick, refs>>
         ELSE /\ tick' = [tick EXCEPT ![t] = "entered"]
              /\ refs' = IF Fixed THEN refs + 1 ELSE refs
    /\ UNCHANGED <<pipe, answer, job, queued, verb, ran, expiredEver, shut, stopping, dropped, hostGone,
                   bridgeGone, touchedFreed>>

\* tick(), 631-635: lock the bridge mutex and swap the queue out.
TakeQueue(t) ==
    /\ tick[t] = "entered"
    /\ touchedFreed' = (touchedFreed \/ bridgeGone)
    /\ IF queued /\ ~bridgeGone
         THEN queued' = FALSE /\ tick' = [tick EXCEPT ![t] = "claiming"] /\ UNCHANGED refs
         ELSE UNCHANGED queued /\ Leave(t)
    /\ UNCHANGED <<pipe, answer, job, verb, ran, expiredEver, updates, shut, stopping, dropped, hostGone,
                   bridgeGone>>

\* 637: claim Pending -> Running by compare-exchange.
Claim(t) ==
    /\ tick[t] = "claiming"
    /\ IF job = "Pending"
         THEN /\ job' = "Running" /\ verb' = "running" /\ ran' = TRUE
              /\ tick' = [tick EXCEPT ![t] = "inVerb"] /\ UNCHANGED refs
         ELSE UNCHANGED <<job, verb, ran>> /\ Leave(t)
    /\ UNCHANGED <<pipe, answer, queued, expiredEver, updates, shut, stopping, dropped, hostGone, bridgeGone,
                   touchedFreed>>

\* 638: the verb runs against Bridge::host and returns.
VerbReturns(t) ==
    /\ tick[t] = "inVerb" /\ verb = "running"
    /\ verb' = "returned" /\ tick' = [tick EXCEPT ![t] = "marking"]
    /\ touchedFreed' = (touchedFreed \/ hostGone)
    /\ UNCHANGED <<pipe, answer, job, queued, ran, expiredEver, updates, refs, shut, stopping, dropped,
                   hostGone, bridgeGone>>

\* The verb blocks inside the host and never returns (worst case of a long command).
VerbHangs ==
    /\ verb = "running" /\ verb' = "hung"
    /\ UNCHANGED <<pipe, answer, job, queued, ran, expiredEver, tick, updates, refs, shut, stopping, dropped,
                   hostGone, bridgeGone, touchedFreed>>

\* 639-643: lock the bridge mutex, store the reply, state = Done.
MarkDone(t) ==
    /\ tick[t] = "marking"
    /\ job' = "Done" /\ tick' = [tick EXCEPT ![t] = "notifying"]
    /\ touchedFreed' = (touchedFreed \/ bridgeGone)
    /\ UNCHANGED <<pipe, answer, queued, verb, ran, expiredEver, updates, refs, shut, stopping, dropped,
                   hostGone, bridgeGone>>

\* 644: wake.notify_all() on the bridge's condition variable, outside the lock; then return.
Notify(t) ==
    /\ tick[t] = "notifying"
    /\ touchedFreed' = (touchedFreed \/ bridgeGone)
    /\ Leave(t)
    /\ UNCHANGED <<pipe, answer, job, queued, verb, ran, expiredEver, updates, shut, stopping, dropped,
                   hostGone, bridgeGone>>

\* ---- the pipe thread ----

\* answer(), 754-756: under the lock, refuse when stopping, else queue the job and wait.
Request ==
    /\ pipe = "idle" /\ job = "none"
    /\ IF stopping
         THEN pipe' = "replied" /\ answer' = "shutting_down" /\ UNCHANGED <<job, queued>>
         ELSE pipe' = "waiting" /\ job' = "Pending" /\ queued' = TRUE /\ UNCHANGED answer
    /\ UNCHANGED <<verb, ran, expiredEver, tick, updates, refs, shut, stopping, dropped, hostGone, bridgeGone,
                   touchedFreed>>

\* 757-763: the timed wait ends (Done, stopping, or the deadline, which can always pass).
WaitEnds ==
    /\ pipe = "waiting"
    /\ CASE job = "Done" ->
              pipe' = "replied" /\ answer' = "result" /\ UNCHANGED job
         [] job = "Pending" ->            \* 759: claim Pending -> Expired
              /\ job' = "Expired" /\ pipe' = "replied"
              /\ answer' = IF stopping THEN "shutting_down" ELSE "timeout"
         [] job = "Running" ->
              IF Fixed
                THEN pipe' = "replied" /\ answer' = "still_running" /\ UNCHANGED job   \* F2
                ELSE pipe' = "waitingNoDeadline" /\ UNCHANGED <<job, answer>>       \* 762
    /\ expiredEver' = (expiredEver \/ job = "Pending")
    /\ UNCHANGED <<queued, verb, ran, tick, updates, refs, shut, stopping, dropped, hostGone,
                   bridgeGone, touchedFreed>>

\* 762: wake.wait(lock, state == Done), with no deadline and no stopping check.
NoDeadlineWaitEnds ==
    /\ pipe = "waitingNoDeadline" /\ job = "Done"
    /\ pipe' = "replied" /\ answer' = "result"
    /\ UNCHANGED <<job, queued, verb, ran, expiredEver, tick, updates, refs, shut, stopping, dropped, hostGone,
                   bridgeGone, touchedFreed>>

\* 700 and 721: the pipe thread returns once stopping is set.
PipeExits ==
    /\ pipe \in {"idle", "replied"} /\ stopping
    /\ pipe' = "exited"
    /\ UNCHANGED <<answer, job, queued, verb, ran, expiredEver, tick, updates, refs, shut, stopping, dropped,
                   hostGone, bridgeGone, touchedFreed>>

\* ---- Disconnect ----

\* 789: bridge.reset() nulls the pointer, then ~Bridge calls stop(): 612-617 set stopping, wake.
DisconnectBegins ==
    /\ shut = "live"
    /\ shut' = "joining" /\ dropped' = TRUE /\ stopping' = TRUE
    /\ UNCHANGED <<pipe, answer, job, queued, verb, ran, expiredEver, tick, updates, refs, hostGone,
                   bridgeGone, touchedFreed>>

\* 618: worker.join() returns once the pipe thread exits. Today 619-625 then release the host.
\* F1: Disconnect returns here and drops the instance's reference.
JoinReturns ==
    /\ shut = "joining" /\ pipe = "exited"
    /\ shut' = "returned"
    /\ hostGone' = IF Fixed THEN hostGone ELSE TRUE
    /\ queued' = IF Fixed THEN queued ELSE FALSE
    /\ UNCHANGED <<pipe, answer, job, verb, ran, expiredEver, tick, updates, refs, stopping, dropped,
                   bridgeGone, touchedFreed>>

\* Today: the Bridge members are destroyed as bridge.reset() finishes.
\* F1: the last reference holder runs the destructor, so only once no Update() holds one.
Free ==
    /\ shut = "returned" /\ (Fixed => refs = 0)
    /\ shut' = "gone" /\ bridgeGone' = TRUE /\ hostGone' = TRUE /\ queued' = FALSE
    /\ UNCHANGED <<pipe, answer, job, verb, ran, expiredEver, tick, updates, refs, stopping, dropped,
                   touchedFreed>>

Moves ==
    \/ \E t \in Ticks : UpdateEnters(t) \/ TakeQueue(t) \/ Claim(t) \/ VerbReturns(t)
                        \/ MarkDone(t) \/ Notify(t)
    \/ VerbHangs \/ Request \/ WaitEnds \/ NoDeadlineWaitEnds \/ PipeExits
    \/ DisconnectBegins \/ JoinReturns \/ Free

\* Nothing else can happen: a correct end, or every thread stuck (the rules catch the stuck ones).
Settled == ~ENABLED Moves /\ UNCHANGED vars

Next == Moves \/ Settled

Spec == Init /\ [][Next]_vars

\* ---- rules ----

\* An expired job never runs.
ExpiredNeverRuns == expiredEver => ~ran

\* The pipe thread never waits, with no deadline, on a verb that will never return.
PipeWaitEnds == ~(pipe = "waitingNoDeadline" /\ verb = "hung")

\* Disconnect always returns: it never joins a pipe thread that waits forever.
DisconnectReturns == ~(shut = "joining" /\ pipe = "waitingNoDeadline" /\ verb = "hung")

\* No thread uses the host or the bridge after it is freed, and the host is never released
\* while a verb is still inside it.
NoUseAfterFree == ~touchedFreed /\ ~(hostGone /\ verb \in {"running", "hung"})
====
