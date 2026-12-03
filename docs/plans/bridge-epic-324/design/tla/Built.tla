---- MODULE Built ----
\* The bridge lifetime as built in PR #332 (fix/bridge-lifetime), checked against the rules that
\* Merged.tla checks for its fixed design. The built plugin has no event stream (no callbacks, no
\* ring, no sender), so only the command path and the lifetime are here. It adds what Merged
\* leaves out: Connect again after Disconnect, more than one request, and a client that streams
\* bytes with no newline. One step per shared read or write, sequentially consistent atomics.
\* Each step's code line is in merged-results.md ("The built design").
\*   - Update() on host threads (two may overlap): live.load(), ++ticksIn, read stopping, read
\*     queued, verbInHost.exchange(true), swap the queue under the mutex, run each job it can claim.
\*   - the pipe thread: checks stopping, reads, answers a line by queueing a job and waiting with a
\*     deadline, writes the reply, checks stopping.
\*   - Connect publishes the bridge in `live`; Disconnect clears `live`, then stop(): stopping, join
\*     the pipe thread, clear the queue, wait at most a bound for ticksIn = 0, then release the host
\*     or set fenceExpired. A bridge is never freed. Shutdown keeps the string suite if any fence
\*     expired.
\* Mut removes one built safeguard:
\*   "NoVerbInHost"      tick() skips verbInHost.exchange(true)
\*   "FlagPerBridge"     verbInHost belongs to the bridge, not the process
\*   "NoStopCheck"       the pipe thread does not check stopping before ReadFile
\*   "CountAfterRead"    tick() reads stopping and queued before ++ticksIn
\*   "QueuedAfterUnlock" tick() clears `queued` after it unlocks the mutex
\*   "NoQueuedCheck"     tick() does not read `queued` before it takes the mutex
\*   "FreeAfterStop"     Disconnect frees the bridge after stop() (undoes the leak)
EXTENDS Naturals, FiniteSets

CONSTANTS Mut, Overlap, Ticks, MaxUpdates, Connects, MaxJobs

Bridges == 1..Connects
Jobs == 1..MaxJobs

VARIABLES
    cur,          \* the latest Connect (0 before the first)
    life,         \* life[b]: none, started, live, failed
    live,         \* the static slot: 0 or a bridge
    dpc,          \* dpc[b], Disconnect: none, halting, joinPipe, clearing, fencing, returned
    stopping, queued, queue,      \* members of Bridge b
    hostGone,     \* hostGone[b]: bridge b released its host suites
    freed,        \* freed[b]: bridge b deleted (only FreeAfterStop)
    fenceExpired, stringsGone, shutDone,
    pipe,         \* pipe[b]: none, top, reading, answering, waiting, replying, exited
    pj,           \* pj[b]: the job the pipe thread waits on
    job, jobs,    \* job[j]: none, Pending, Running, Done, Expired; jobs made so far
    tick, tb,     \* tick[t]: the step of Update t; tb[t]: the bridge it loaded
    local, tj, tq, hung, updates,
    vih,          \* verbInHost; one flag, or one per bridge under FlagPerBridge
    touchedFreed, stringAfterRelease, emptyTickLocked  \* ghosts

lifeV == <<cur, life, live, dpc, hostGone, freed, fenceExpired, stringsGone, shutDone>>
bridgeV == <<stopping, queued, queue>>
pipeV == <<pipe, pj, job, jobs>>
tickV == <<tick, tb, local, tj, tq, hung, updates, vih>>
ghostV == <<touchedFreed, stringAfterRelease, emptyTickLocked>>
vars == <<lifeV, bridgeV, pipeV, tickV, ghostV>>

Key(b) == IF Mut = "FlagPerBridge" THEN b ELSE 1
TicksIn(b) == Cardinality({t \in Ticks : tb[t] = b /\ tick[t] \notin {"out", "loaded", "early", "lateCount"}})
Ended(b) == life[b] = "failed" \/ dpc[b] = "returned"

Init ==
    /\ cur = 0 /\ life = [b \in Bridges |-> "none"] /\ live = 0 /\ dpc = [b \in Bridges |-> "none"]
    /\ stopping = [b \in Bridges |-> FALSE] /\ queued = [b \in Bridges |-> FALSE]
    /\ queue = [b \in Bridges |-> {}]
    /\ hostGone = [b \in Bridges |-> FALSE] /\ freed = [b \in Bridges |-> FALSE]
    /\ fenceExpired = FALSE /\ stringsGone = FALSE /\ shutDone = FALSE
    /\ pipe = [b \in Bridges |-> "none"] /\ pj = [b \in Bridges |-> 0]
    /\ job = [j \in Jobs |-> "none"] /\ jobs = 0
    /\ tick = [t \in Ticks |-> "out"] /\ tb = [t \in Ticks |-> 0] /\ local = [t \in Ticks |-> {}]
    /\ tj = [t \in Ticks |-> 0] /\ tq = [t \in Ticks |-> TRUE] /\ hung = [t \in Ticks |-> FALSE]
    /\ updates = 0 /\ vih = [b \in Bridges |-> FALSE]
    /\ touchedFreed = FALSE /\ stringAfterRelease = FALSE /\ emptyTickLocked = FALSE

\* ---- Connect ----

NextConnect ==
    /\ cur < Connects /\ ~shutDone /\ (IF cur = 0 THEN TRUE ELSE Ended(cur))
    /\ cur' = cur + 1
    /\ UNCHANGED <<life, live, dpc, hostGone, freed, fenceExpired, stringsGone, shutDone,
                   bridgeV, pipeV, tickV, ghostV>>

\* start(): attach, create the pipe and events, spawn the pipe thread (the last step that can fail).
StartSpawns ==
    /\ cur > 0 /\ life[cur] = "none"
    /\ life' = [life EXCEPT ![cur] = "started"] /\ pipe' = [pipe EXCEPT ![cur] = "top"]
    /\ UNCHANGED <<cur, live, dpc, hostGone, freed, fenceExpired, stringsGone, shutDone,
                   bridgeV, pj, job, jobs, tickV, ghostV>>

\* A step before the thread fails: stop() on a bridge never published (no thread, no tick), freed.
StartFails ==
    /\ cur > 0 /\ life[cur] = "none"
    /\ life' = [life EXCEPT ![cur] = "failed"] /\ hostGone' = [hostGone EXCEPT ![cur] = TRUE]
    /\ UNCHANGED <<cur, live, dpc, freed, fenceExpired, stringsGone, shutDone, bridgeV, pipeV, tickV, ghostV>>

Publish ==
    /\ cur > 0 /\ life[cur] = "started"
    /\ life' = [life EXCEPT ![cur] = "live"] /\ live' = cur
    /\ UNCHANGED <<cur, dpc, hostGone, freed, fenceExpired, stringsGone, shutDone, bridgeV, pipeV, tickV, ghostV>>

\* ---- Disconnect: end() then stop() ----

ClearSlot(b) ==
    /\ life[b] = "live" /\ dpc[b] = "none"
    /\ live' = 0 /\ dpc' = [dpc EXCEPT ![b] = "halting"]
    /\ UNCHANGED <<cur, life, hostGone, freed, fenceExpired, stringsGone, shutDone, bridgeV, pipeV, tickV, ghostV>>

Halt(b) ==
    /\ dpc[b] = "halting"
    /\ stopping' = [stopping EXCEPT ![b] = TRUE] /\ dpc' = [dpc EXCEPT ![b] = "joinPipe"]
    /\ UNCHANGED <<cur, life, live, hostGone, freed, fenceExpired, stringsGone, shutDone, queued, queue,
                   pipeV, tickV, ghostV>>

JoinPipe(b) ==
    /\ dpc[b] = "joinPipe" /\ pipe[b] = "exited"
    /\ dpc' = [dpc EXCEPT ![b] = "clearing"]
    /\ UNCHANGED <<cur, life, live, hostGone, freed, fenceExpired, stringsGone, shutDone, bridgeV, pipeV,
                   tickV, ghostV>>

ClearQueue(b) ==
    /\ dpc[b] = "clearing"
    /\ queue' = [queue EXCEPT ![b] = {}] /\ queued' = [queued EXCEPT ![b] = FALSE]
    /\ dpc' = [dpc EXCEPT ![b] = "fencing"]
    /\ UNCHANGED <<cur, life, live, hostGone, freed, fenceExpired, stringsGone, shutDone, stopping, pipeV,
                   tickV, ghostV>>

FenceDone(b) ==
    /\ dpc[b] = "fencing" /\ TicksIn(b) = 0
    /\ hostGone' = [hostGone EXCEPT ![b] = TRUE] /\ dpc' = [dpc EXCEPT ![b] = "returned"]
    /\ freed' = IF Mut = "FreeAfterStop" THEN [freed EXCEPT ![b] = TRUE] ELSE freed
    /\ UNCHANGED <<cur, life, live, fenceExpired, stringsGone, shutDone, bridgeV, pipeV, tickV, ghostV>>

\* The bound passes with a tick still counted.
FenceTimesOut(b) ==
    /\ dpc[b] = "fencing" /\ TicksIn(b) > 0
    /\ fenceExpired' = TRUE /\ dpc' = [dpc EXCEPT ![b] = "returned"]
    /\ freed' = IF Mut = "FreeAfterStop" THEN [freed EXCEPT ![b] = TRUE] ELSE freed
    /\ UNCHANGED <<cur, life, live, hostGone, stringsGone, shutDone, bridgeV, pipeV, tickV, ghostV>>

StopStep(b) == ClearSlot(b) \/ Halt(b) \/ JoinPipe(b) \/ ClearQueue(b) \/ FenceDone(b) \/ FenceTimesOut(b)

Shutdown ==
    /\ ~shutDone /\ cur > 0 /\ Ended(cur)
    /\ shutDone' = TRUE /\ stringsGone' = ~fenceExpired
    /\ UNCHANGED <<cur, life, live, dpc, hostGone, freed, fenceExpired, bridgeV, pipeV, tickV, ghostV>>

\* ---- the pipe thread of bridge b, with one client that is always connected ----

PipeTop(b) ==
    /\ pipe[b] = "top"
    /\ pipe' = [pipe EXCEPT ![b] = IF stopping[b] /\ Mut # "NoStopCheck" THEN "exited" ELSE "reading"]
    /\ UNCHANGED <<lifeV, bridgeV, pj, job, jobs, tickV, ghostV>>

\* No bytes waiting: the read waits on the stop event too.
ReadStopped(b) ==
    /\ pipe[b] = "reading" /\ stopping[b]
    /\ pipe' = [pipe EXCEPT ![b] = "exited"]
    /\ UNCHANGED <<lifeV, bridgeV, pj, job, jobs, tickV, ghostV>>

\* The client writes bytes with no newline: the read completes at once, back to the loop top.
ClientBytes(b) ==
    /\ pipe[b] = "reading"
    /\ pipe' = [pipe EXCEPT ![b] = "top"]
    /\ UNCHANGED <<lifeV, bridgeV, pj, job, jobs, tickV, ghostV>>

ClientLine(b) ==
    /\ pipe[b] = "reading" /\ jobs < MaxJobs
    /\ pipe' = [pipe EXCEPT ![b] = "answering"]
    /\ UNCHANGED <<lifeV, bridgeV, pj, job, jobs, tickV, ghostV>>

\* answer(): under the mutex, refuse if stopping, else queue the job and set `queued`.
Answer(b) ==
    /\ pipe[b] = "answering"
    /\ IF stopping[b]
         THEN pipe' = [pipe EXCEPT ![b] = "replying"] /\ UNCHANGED <<bridgeV, pj, job, jobs>>
         ELSE LET j == jobs + 1 IN
              /\ jobs' = j /\ job' = [job EXCEPT ![j] = "Pending"] /\ pj' = [pj EXCEPT ![b] = j]
              /\ queue' = [queue EXCEPT ![b] = @ \cup {j}] /\ queued' = [queued EXCEPT ![b] = TRUE]
              /\ pipe' = [pipe EXCEPT ![b] = "waiting"] /\ UNCHANGED stopping
    /\ UNCHANGED <<lifeV, tickV, ghostV>>

\* The timed wait ends (done, stop, or the deadline). Pending -> Expired by CAS; Running answers
\* still_running.
WaitEnds(b) ==
    /\ pipe[b] = "waiting"
    /\ job' = IF job[pj[b]] = "Pending" THEN [job EXCEPT ![pj[b]] = "Expired"] ELSE job
    /\ pipe' = [pipe EXCEPT ![b] = "replying"]
    /\ UNCHANGED <<lifeV, bridgeV, pj, jobs, tickV, ghostV>>

\* Write the reply, then `if (stopping) return false`.
Reply(b) ==
    /\ pipe[b] = "replying"
    /\ pipe' = [pipe EXCEPT ![b] = IF stopping[b] THEN "exited" ELSE "top"]
    /\ UNCHANGED <<lifeV, bridgeV, pj, job, jobs, tickV, ghostV>>

PipeStep(b) == PipeTop(b) \/ ReadStopped(b) \/ Answer(b) \/ WaitEnds(b) \/ Reply(b)

\* ---- Update() ----

TouchBridge(t) == touchedFreed' = (touchedFreed \/ freed[tb[t]])

UpdateEnters(t) ==
    /\ tick[t] = "out" /\ updates < MaxUpdates /\ ~shutDone
    /\ Overlap \/ \A u \in Ticks : tick[u] = "out"
    /\ updates' = updates + 1
    /\ IF live # 0 THEN tick' = [tick EXCEPT ![t] = "loaded"] /\ tb' = [tb EXCEPT ![t] = live]
                   ELSE UNCHANGED <<tick, tb>>
    /\ UNCHANGED <<lifeV, bridgeV, pipeV, local, tj, tq, hung, vih, ghostV>>

\* ++ticksIn. CountAfterRead: the reads come first ("early", uncounted), then the count.
Count(t) ==
    /\ tick[t] = "loaded" /\ TouchBridge(t)
    /\ tick' = [tick EXCEPT ![t] = IF Mut = "CountAfterRead" THEN "early" ELSE "counted"]
    /\ UNCHANGED <<lifeV, bridgeV, pipeV, tb, local, tj, tq, hung, updates, vih, stringAfterRelease, emptyTickLocked>>

\* CountAfterRead only: read stopping and queued, then count.
EarlyRead(t) ==
    /\ tick[t] = "early" /\ TouchBridge(t)
    /\ tick' = [tick EXCEPT ![t] = IF stopping[tb[t]] \/ ~queued[tb[t]] THEN "out" ELSE "lateCount"]
    /\ UNCHANGED <<lifeV, bridgeV, pipeV, tb, local, tj, tq, hung, updates, vih, stringAfterRelease, emptyTickLocked>>

LateCount(t) ==
    /\ tick[t] = "lateCount" /\ TouchBridge(t)
    /\ tick' = [tick EXCEPT ![t] = "flagging"]
    /\ UNCHANGED <<lifeV, bridgeV, pipeV, tb, local, tj, tq, hung, updates, vih, stringAfterRelease, emptyTickLocked>>

ReadStopping(t) ==
    /\ tick[t] = "counted" /\ TouchBridge(t)
    /\ tick' = [tick EXCEPT ![t] = IF stopping[tb[t]] THEN "leaving" ELSE "checkQueued"]
    /\ UNCHANGED <<lifeV, bridgeV, pipeV, tb, local, tj, tq, hung, updates, vih, stringAfterRelease, emptyTickLocked>>

ReadQueued(t) ==
    /\ tick[t] = "checkQueued" /\ TouchBridge(t)
    /\ tq' = [tq EXCEPT ![t] = queued[tb[t]]]
    /\ tick' = [tick EXCEPT ![t] = IF queued[tb[t]] \/ Mut = "NoQueuedCheck" THEN "flagging" ELSE "leaving"]
    /\ UNCHANGED <<lifeV, bridgeV, pipeV, tb, local, tj, hung, updates, vih, stringAfterRelease, emptyTickLocked>>

Flag(t) ==
    /\ tick[t] = "flagging"
    /\ IF vih[Key(tb[t])] /\ Mut # "NoVerbInHost"
         THEN tick' = [tick EXCEPT ![t] = "leaving"] /\ UNCHANGED vih
         ELSE tick' = [tick EXCEPT ![t] = "swapping"] /\ vih' = [vih EXCEPT ![Key(tb[t])] = TRUE]
    /\ UNCHANGED <<lifeV, bridgeV, pipeV, tb, local, tj, tq, hung, updates, ghostV>>

\* Under the mutex: take the queue, clear `queued`. QueuedAfterUnlock clears it in a later step.
Swap(t) ==
    /\ tick[t] = "swapping" /\ TouchBridge(t)
    /\ emptyTickLocked' = (emptyTickLocked \/ ~tq[t])
    /\ local' = [local EXCEPT ![t] = queue[tb[t]]] /\ queue' = [queue EXCEPT ![tb[t]] = {}]
    /\ IF Mut = "QueuedAfterUnlock"
         THEN tick' = [tick EXCEPT ![t] = "unflagging"] /\ UNCHANGED queued
         ELSE tick' = [tick EXCEPT ![t] = "looping"] /\ queued' = [queued EXCEPT ![tb[t]] = FALSE]
    /\ UNCHANGED <<lifeV, stopping, pipeV, tb, tj, tq, hung, updates, vih, stringAfterRelease>>

Unflag(t) ==
    /\ tick[t] = "unflagging" /\ TouchBridge(t)
    /\ queued' = [queued EXCEPT ![tb[t]] = FALSE] /\ tick' = [tick EXCEPT ![t] = "looping"]
    /\ UNCHANGED <<lifeV, stopping, queue, pipeV, tb, local, tj, tq, hung, updates, vih, stringAfterRelease,
                   emptyTickLocked>>

\* Next job: claim Pending -> Running by CAS, or skip it. None left: lower the flag.
Loop(t) ==
    /\ tick[t] = "looping"
    /\ IF local[t] = {}
         THEN tick' = [tick EXCEPT ![t] = "lowering"] /\ UNCHANGED <<local, tj, job>>
         ELSE LET j == CHOOSE x \in local[t] : \A y \in local[t] : x <= y IN
              /\ local' = [local EXCEPT ![t] = @ \ {j}]
              /\ IF job[j] = "Pending"
                   THEN job' = [job EXCEPT ![j] = "Running"] /\ tj' = [tj EXCEPT ![t] = j]
                        /\ tick' = [tick EXCEPT ![t] = "inVerb"]
                   ELSE UNCHANGED <<job, tj, tick>>
    /\ UNCHANGED <<lifeV, bridgeV, pj, jobs, pipe, tb, tq, hung, updates, vih, ghostV>>

\* The verb's host and string calls return.
VerbReturns(t) ==
    /\ tick[t] = "inVerb" /\ ~hung[t]
    /\ stringAfterRelease' = (stringAfterRelease \/ stringsGone)
    /\ tick' = [tick EXCEPT ![t] = "marking"]
    /\ UNCHANGED <<lifeV, bridgeV, pipeV, tb, local, tj, tq, hung, updates, vih, touchedFreed, emptyTickLocked>>

VerbHangs(t) ==
    /\ tick[t] = "inVerb" /\ ~hung[t] /\ hung' = [hung EXCEPT ![t] = TRUE]
    /\ UNCHANGED <<lifeV, bridgeV, pipeV, tick, tb, local, tj, tq, updates, vih, ghostV>>

\* Under the mutex: store the reply, state = Done; notify.
Mark(t) ==
    /\ tick[t] = "marking" /\ TouchBridge(t)
    /\ job' = [job EXCEPT ![tj[t]] = "Done"] /\ tick' = [tick EXCEPT ![t] = "looping"]
    /\ UNCHANGED <<lifeV, bridgeV, pipe, pj, jobs, tb, local, tj, tq, hung, updates, vih, stringAfterRelease,
                   emptyTickLocked>>

\* ~Lower: verbInHost = false.
Lower(t) ==
    /\ tick[t] = "lowering"
    /\ vih' = [vih EXCEPT ![Key(tb[t])] = FALSE] /\ tick' = [tick EXCEPT ![t] = "leaving"]
    /\ UNCHANGED <<lifeV, bridgeV, pipeV, tb, local, tj, tq, hung, updates, ghostV>>

\* ~Leave: --ticksIn.
Leave(t) ==
    /\ tick[t] = "leaving" /\ TouchBridge(t)
    /\ tick' = [tick EXCEPT ![t] = "out"]
    /\ UNCHANGED <<lifeV, bridgeV, pipeV, tb, local, tj, tq, hung, updates, vih, stringAfterRelease, emptyTickLocked>>

TickStep(t) ==
    Count(t) \/ EarlyRead(t) \/ LateCount(t) \/ ReadStopping(t) \/ ReadQueued(t) \/ Flag(t) \/ Swap(t)
    \/ Unflag(t) \/ Loop(t) \/ VerbReturns(t) \/ Mark(t) \/ Lower(t) \/ Leave(t)

Moves ==
    \/ NextConnect \/ StartSpawns \/ StartFails \/ Publish \/ Shutdown
    \/ \E b \in Bridges : StopStep(b) \/ PipeStep(b) \/ ClientBytes(b) \/ ClientLine(b)
    \/ \E t \in Ticks : UpdateEnters(t) \/ TickStep(t) \/ VerbHangs(t)

Settled == ~ENABLED Moves /\ UNCHANGED vars

Next == Moves \/ Settled

Spec == Init /\ [][Next]_vars

\* Fair: every plugin thread keeps running. Not fair: the host calling Update, a verb that hangs,
\* the client, Connect, Disconnect beginning, and Shutdown.
FairSpec ==
    /\ Spec
    /\ \A b \in Bridges : WF_vars(Halt(b) \/ JoinPipe(b) \/ ClearQueue(b) \/ FenceDone(b) \/ FenceTimesOut(b))
    /\ \A b \in Bridges : WF_vars(PipeStep(b))
    /\ \A t \in Ticks : WF_vars(TickStep(t))

\* ---- rules ----

TypeOK ==
    /\ cur \in 0..Connects /\ live \in 0..Connects /\ jobs \in 0..MaxJobs
    /\ \A b \in Bridges : TicksIn(b) \in Nat

InHost == {t \in Ticks : tick[t] = "inVerb"}   \* a verb inside the host, running or hung

\* As in Merged: no use of a freed bridge, and no host-suite release under a verb of that bridge.
NoUseAfterFree == ~touchedFreed /\ \A t \in InHost : ~hostGone[tb[t]]

\* As in Merged, and stricter: a verb still inside the host counts as a string call.
NoStringAfterRelease == ~stringAfterRelease /\ (InHost # {} => ~stringsGone)

OneVerbInHost == Cardinality(InHost) <= 1

\* A tick never waits: each step after it enters is enabled until it is inside a verb (the
\* host's own call), and a tick that read `queued` false never takes the mutex.
TickNeverBlocks == \A t \in Ticks : tick[t] \notin {"out", "inVerb"} => ENABLED TickStep(t)
EmptyTickLockFree == ~emptyTickLocked

\* The queue never holds a job while `queued` says it is empty.
QueuedTracksQueue == \A b \in Bridges : queue[b] # {} => queued[b]

\* Liveness (FairSpec): Disconnect returns, and a pipe wait ends.
DisconnectEnds == \A b \in Bridges : dpc[b] = "halting" ~> dpc[b] = "returned"
PipeWaitEnds == \A b \in Bridges : pipe[b] = "waiting" ~> pipe[b] # "waiting"
====
