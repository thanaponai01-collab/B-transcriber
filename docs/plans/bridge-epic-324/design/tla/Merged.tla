---- MODULE Merged ----
\* CutDeck Bridge v0.2 as it will be built: PLAN.md S1 (lifetime) and B10 (event stream, the
\* merged design in events-judge.md), in one model. One step per shared read or write, so every
\* interleaving of these threads is checked (sequentially consistent atomics):
\*   - callbacks on any host thread: inflight++, read accepting, copy the string with the host
\*     string suite (into a local buffer, before the claim), claim a ring index, publish it,
\*     inflight--. They touch only statics, never the Bridge. Ring full: drop the newest event.
\*   - the sender thread: drains published slots in index order (it stops at the first claimed
\*     but unpublished one), stamps seq = seq + 1 + dropped.exchange(0), writes to at most one
\*     client, kicks a client whose write is pending too long, and alone disconnects and listens.
\*     With no client it still drains and advances seq.
\*   - Update() on host threads (two may overlap) and the command pipe thread (S1 F1/F2).
\*   - start (it can fail), Disconnect -> stop(), and Shutdown, concurrent with all of the above.
\*
\* Fix switches (FALSE = the design as written in PLAN.md):
\*   HostFence      stop() also waits, with a bound, for Update() calls in flight (S1's overlap
\*                  counter), and on timeout keeps the host suites and the string suite.
\*   FoldWhenEmpty  the sender stamps seq + 1 per event and folds `dropped` into seq only when
\*                  the ring is empty, after the exchange (checked in two steps).
\* Mut undoes one design choice (on top of the fixes) to show the rule that choice protects:
\*   "AcceptEarly"    start() sets accepting before the sender runs
\*   "CopyOutside"    the string copy happens before inflight++ / accepting
\*   "ReleaseStrings" Shutdown releases the string suite even when the fence expired
\*   "UnboundedFence" stop() waits for inflight = 0 with no bound
\*   "ProducerSeq"    each callback takes its seq with fetch_add before it claims a slot
\*   "NoDeadline"     the pipe thread waits for a running job with no deadline (undoes F2)
\*   "FreeEarly"      Disconnect frees the bridge when it clears the slot (undoes F1)
EXTENDS Naturals, Sequences, FiniteSets

CONSTANTS HostFence, FoldWhenEmpty, Mut, Overlap,
          Writers, RingSize, MaxEvents, MaxConnects, Ticks, MaxUpdates

VARIABLES
    \* lifetime
    life,        \* starting, spawned, live, failed
    dpc,         \* stop(): none, fencing, halting, joinSender, joinPipe, tickFence, releasing, clearing, returned
    accepting, inflight, fenceExpired, leakHost, stopping,
    slot,        \* the static shared_ptr slot holds the bridge
    freed,       \* the bridge object is deleted (by the last holder)
    hostGone,    \* host suites released (stop)
    stringsGone, \* string suite released (Shutdown)
    shutDone,    \* Shutdown ran
    \* callbacks and the static ring
    wpc, fired, myIdx, mySeq, pseq,
    st, clk, sseq, head, tail, dropped, clock, pendingDrops,
    \* sender, client
    spc, seq, out, held, heldClks, gapSeqs, foldedMax, earlyGap,
    connected, listening, greeted, cgen, helloSeq, got,
    \* command path
    pipe, job, queued, verb, tick, updates,
    \* ghosts
    touchedFreed, stringAfterRelease

lifeVars == <<life, dpc, accepting, inflight, fenceExpired, leakHost, stopping, slot, freed, hostGone, stringsGone, shutDone>>
cbVars == <<wpc, fired, myIdx, mySeq, pseq>>
ringVars == <<st, clk, sseq, head, tail, dropped, clock, pendingDrops>>
sendVars == <<spc, seq, out, held, heldClks, gapSeqs, foldedMax, earlyGap>>
clientVars == <<connected, listening, greeted, cgen, helloSeq, got>>
cmdVars == <<pipe, job, queued, verb, tick, updates>>
ghostVars == <<touchedFreed, stringAfterRelease>>
vars == <<lifeVars, cbVars, ringVars, sendVars, clientVars, cmdVars, ghostVars>>

Idx == 0..(MaxEvents - 1)
Max(a, b) == IF a > b THEN a ELSE b
MaxOf(S) == IF S = {} THEN 0 ELSE CHOOSE x \in S : \A y \in S : y <= x
TicksIn == Cardinality({t \in Ticks : tick[t] # "out"})   \* Update() calls holding a reference

Init ==
    /\ life = "starting" /\ dpc = "none"
    /\ accepting = (Mut = "AcceptEarly") /\ inflight = 0 /\ fenceExpired = FALSE /\ leakHost = FALSE
    /\ stopping = FALSE /\ slot = FALSE /\ freed = FALSE /\ hostGone = FALSE /\ stringsGone = FALSE
    /\ shutDone = FALSE
    /\ wpc = [w \in Writers |-> "idle"] /\ fired = 0 /\ myIdx = [w \in Writers |-> 0]
    /\ mySeq = [w \in Writers |-> 0] /\ pseq = 0
    /\ st = [i \in Idx |-> "free"] /\ clk = [i \in Idx |-> 0] /\ sseq = [i \in Idx |-> 0]
    /\ head = 0 /\ tail = 0 /\ dropped = 0 /\ clock = 0 /\ pendingDrops = {}
    /\ spc = "none" /\ seq = 0 /\ out = 0 /\ held = 0 /\ heldClks = {} /\ gapSeqs = {}
    /\ foldedMax = 0 /\ earlyGap = FALSE
    /\ connected = FALSE /\ listening = FALSE /\ greeted = FALSE /\ cgen = 0 /\ helloSeq = 0 /\ got = <<>>
    /\ pipe = "none" /\ job = "none" /\ queued = FALSE /\ verb = "idle"
    /\ tick = [t \in Ticks |-> "out"] /\ updates = 0
    /\ touchedFreed = FALSE /\ stringAfterRelease = FALSE

\* ---- start(): attach, create pipes and events, spawn threads; any step can fail ----

\* A creation step fails before any thread exists (e.g. another Premiere owns the pipe name).
\* start() cleans up and returns the error; no stop() runs and the slot stays empty.
StartFails ==
    /\ life = "starting" /\ life' = "failed"
    /\ UNCHANGED <<dpc, accepting, inflight, fenceExpired, leakHost, stopping, slot, freed, hostGone,
                   stringsGone, shutDone, cbVars, ringVars, sendVars, clientVars, cmdVars, ghostVars>>

StartSpawns ==
    /\ life = "starting" /\ life' = "spawned"
    /\ spc' = "idle" /\ pipe' = "idle" /\ listening' = TRUE
    /\ UNCHANGED <<dpc, accepting, inflight, fenceExpired, leakHost, stopping, slot, freed, hostGone,
                   stringsGone, shutDone, cbVars, ringVars, seq, out, held, heldClks, gapSeqs, foldedMax,
                   earlyGap, connected, greeted, cgen, helloSeq, got, job, queued, verb, tick, updates,
                   ghostVars>>

\* Once the sender runs: accepting = true, and connect() stores the bridge in the static slot.
StartAccepts ==
    /\ life = "spawned" /\ spc # "none"
    /\ life' = "live" /\ accepting' = TRUE /\ slot' = TRUE
    /\ UNCHANGED <<dpc, inflight, fenceExpired, leakHost, stopping, freed, hostGone, stringsGone, shutDone,
                   cbVars, ringVars, sendVars, clientVars, cmdVars, ghostVars>>

\* ---- callbacks (any host thread; statics only) ----

TouchStrings == stringAfterRelease' = (stringAfterRelease \/ stringsGone)

Fire(w) ==
    /\ wpc[w] = "idle" /\ fired < MaxEvents /\ ~shutDone
    /\ fired' = fired + 1
    /\ IF Mut = "CopyOutside"
         THEN wpc' = [wpc EXCEPT ![w] = "precopy"] /\ UNCHANGED inflight
         ELSE wpc' = [wpc EXCEPT ![w] = "counted"] /\ inflight' = inflight + 1
    /\ UNCHANGED <<myIdx, mySeq, pseq, ringVars, life, dpc, accepting, fenceExpired, leakHost, stopping, slot,
                   freed, hostGone, stringsGone, shutDone, sendVars, clientVars, cmdVars, ghostVars>>

\* Mutant only: copy first, count after.
PreCopy(w) ==
    /\ wpc[w] = "precopy" /\ TouchStrings
    /\ wpc' = [wpc EXCEPT ![w] = "precount"]
    /\ UNCHANGED <<fired, myIdx, mySeq, pseq, ringVars, lifeVars, sendVars, clientVars, cmdVars, touchedFreed>>

PreCount(w) ==
    /\ wpc[w] = "precount" /\ inflight' = inflight + 1
    /\ wpc' = [wpc EXCEPT ![w] = "counted"]
    /\ UNCHANGED <<fired, myIdx, mySeq, pseq, ringVars, life, dpc, accepting, fenceExpired, leakHost, stopping,
                   slot, freed, hostGone, stringsGone, shutDone, sendVars, clientVars, cmdVars, ghostVars>>

CheckAccepting(w) ==
    /\ wpc[w] = "counted"
    /\ IF accepting
         THEN wpc' = [wpc EXCEPT ![w] = IF Mut = "CopyOutside" THEN "claiming" ELSE "copying"]
              /\ UNCHANGED inflight
         ELSE wpc' = [wpc EXCEPT ![w] = "idle"] /\ inflight' = inflight - 1
    /\ UNCHANGED <<fired, myIdx, mySeq, pseq, ringVars, life, dpc, accepting, fenceExpired, leakHost, stopping,
                   slot, freed, hostGone, stringsGone, shutDone, sendVars, clientVars, cmdVars, ghostVars>>

\* CopyToUTF8String into a local buffer. Mutant ProducerSeq: then seq = nextSeq.fetch_add(1).
Copy(w) ==
    /\ wpc[w] = "copying" /\ TouchStrings
    /\ wpc' = [wpc EXCEPT ![w] = "claiming"]
    /\ IF Mut = "ProducerSeq"
         THEN mySeq' = [mySeq EXCEPT ![w] = pseq + 1] /\ pseq' = pseq + 1
         ELSE UNCHANGED <<mySeq, pseq>>
    /\ UNCHANGED <<fired, myIdx, ringVars, lifeVars, sendVars, clientVars, cmdVars, touchedFreed>>

\* The host's string call never returns on this thread.
CopyHangs(w) ==
    /\ wpc[w] = "copying" /\ wpc' = [wpc EXCEPT ![w] = "hung"]
    /\ UNCHANGED <<fired, myIdx, mySeq, pseq, ringVars, lifeVars, sendVars, clientVars, cmdVars, ghostVars>>

\* CAS on the claim index; full ring: drop the newest and count it.
Claim(w) ==
    /\ wpc[w] = "claiming"
    /\ clock' = clock + 1
    /\ IF tail - head = RingSize
         THEN /\ dropped' = dropped + 1 /\ pendingDrops' = pendingDrops \cup {clock + 1}
              /\ inflight' = inflight - 1 /\ wpc' = [wpc EXCEPT ![w] = "idle"]
              /\ gapSeqs' = IF Mut = "ProducerSeq" THEN gapSeqs \cup {mySeq[w]} ELSE gapSeqs
              /\ UNCHANGED <<st, clk, sseq, tail, myIdx>>
         ELSE /\ st' = [st EXCEPT ![tail] = "claimed"] /\ clk' = [clk EXCEPT ![tail] = clock + 1]
              /\ sseq' = [sseq EXCEPT ![tail] = mySeq[w]]
              /\ myIdx' = [myIdx EXCEPT ![w] = tail] /\ tail' = tail + 1
              /\ wpc' = [wpc EXCEPT ![w] = "publishing"]
              /\ UNCHANGED <<dropped, pendingDrops, inflight, gapSeqs>>
    /\ UNCHANGED <<fired, mySeq, pseq, head, life, dpc, accepting, fenceExpired, leakHost, stopping, slot, freed,
                   hostGone, stringsGone, shutDone, spc, seq, out, held, heldClks, foldedMax, earlyGap,
                   clientVars, cmdVars, ghostVars>>

\* Fill the slot, publish it, SetEvent(static wake), inflight--.
Publish(w) ==
    /\ wpc[w] = "publishing"
    /\ st' = [st EXCEPT ![myIdx[w]] = "published"]
    /\ inflight' = inflight - 1 /\ wpc' = [wpc EXCEPT ![w] = "idle"]
    /\ UNCHANGED <<fired, myIdx, mySeq, pseq, clk, sseq, head, tail, dropped, clock, pendingDrops,
                   life, dpc, accepting, fenceExpired, leakHost, stopping, slot, freed, hostGone, stringsGone,
                   shutDone, sendVars, clientVars, cmdVars, ghostVars>>

CallbackStep(w) == PreCopy(w) \/ PreCount(w) \/ CheckAccepting(w) \/ Copy(w) \/ Claim(w) \/ Publish(w)

\* ---- the sender thread ----

Live == connected /\ greeted

\* Take the next slot if it is published, stamp it, and write it (or discard it with no client).
Drain ==
    /\ spc = "idle" /\ ~stopping /\ head < tail /\ st[head] = "published"
    /\ LET fold == ~FoldWhenEmpty /\ Mut # "ProducerSeq"
           s == IF Mut = "ProducerSeq" THEN sseq[head]
                ELSE seq + 1 + (IF fold THEN dropped ELSE 0)
           fm == IF fold THEN Max(foldedMax, MaxOf(pendingDrops)) ELSE foldedMax
       IN /\ seq' = s
          /\ IF fold
               THEN /\ dropped' = 0 /\ pendingDrops' = {}
                    /\ gapSeqs' = gapSeqs \cup ((seq + 1)..(seq + dropped))
               ELSE UNCHANGED <<dropped, pendingDrops, gapSeqs>>
          /\ foldedMax' = fm /\ earlyGap' = (earlyGap \/ clk[head] < fm)
          /\ IF Live THEN spc' = "writing" /\ out' = s ELSE UNCHANGED <<spc, out>>
    /\ st' = [st EXCEPT ![head] = "taken"] /\ head' = head + 1
    /\ UNCHANGED <<clk, sseq, tail, clock, held, heldClks, lifeVars, cbVars, clientVars, cmdVars, ghostVars>>

\* Fix FoldWhenEmpty, step 1: d = dropped.exchange(0).
FoldTake ==
    /\ FoldWhenEmpty /\ spc = "idle" /\ ~stopping /\ dropped > 0
    /\ held' = dropped /\ heldClks' = pendingDrops /\ dropped' = 0 /\ pendingDrops' = {}
    /\ spc' = "folding"
    /\ UNCHANGED <<st, clk, sseq, head, tail, clock, seq, out, gapSeqs, foldedMax, earlyGap,
                   lifeVars, cbVars, clientVars, cmdVars, ghostVars>>

\* Step 2: if nothing is claimed past head, the drops go out as a gap; else put them back.
FoldCheck ==
    /\ spc = "folding"
    /\ IF head = tail
         THEN /\ seq' = seq + held /\ gapSeqs' = gapSeqs \cup ((seq + 1)..(seq + held))
              /\ foldedMax' = Max(foldedMax, MaxOf(heldClks))
              /\ IF Live THEN spc' = "writing" /\ out' = seq + held ELSE spc' = "idle" /\ UNCHANGED out
              /\ UNCHANGED <<dropped, pendingDrops>>
         ELSE /\ dropped' = dropped + held /\ pendingDrops' = pendingDrops \cup heldClks
              /\ spc' = "idle" /\ UNCHANGED <<seq, out, gapSeqs, foldedMax>>
    /\ held' = 0 /\ heldClks' = {}
    /\ UNCHANGED <<st, clk, sseq, head, tail, clock, earlyGap, lifeVars, cbVars, clientVars, cmdVars, ghostVars>>

\* The sender sees the new client and writes hello (epoch, current seq).
Greet ==
    /\ spc = "idle" /\ ~stopping /\ connected /\ ~greeted
    /\ greeted' = TRUE /\ helloSeq' = seq /\ got' = <<>>
    /\ UNCHANGED <<connected, listening, cgen, lifeVars, cbVars, ringVars, sendVars, cmdVars, ghostVars>>

WriteDone ==
    /\ spc = "writing" /\ connected
    /\ got' = Append(got, out) /\ spc' = "idle"
    /\ UNCHANGED <<connected, listening, greeted, cgen, helloSeq, seq, out, held, heldClks, gapSeqs,
                   foldedMax, earlyGap, lifeVars, cbVars, ringVars, cmdVars, ghostVars>>

\* A write pending past 2 s: cancel it, disconnect the client, listen again.
Kick ==
    /\ spc = "writing" /\ connected
    /\ spc' = "idle" /\ connected' = FALSE /\ greeted' = FALSE /\ listening' = TRUE
    /\ UNCHANGED <<cgen, helloSeq, got, seq, out, held, heldClks, gapSeqs, foldedMax, earlyGap,
                   lifeVars, cbVars, ringVars, cmdVars, ghostVars>>

\* The client is gone (the pending read or the write fails): disconnect and listen again.
Relisten ==
    /\ spc \in {"idle", "writing"} /\ ~stopping /\ ~connected /\ ~listening
    /\ spc' = "idle" /\ greeted' = FALSE /\ listening' = TRUE
    /\ UNCHANGED <<connected, cgen, helloSeq, got, seq, out, held, heldClks, gapSeqs, foldedMax, earlyGap,
                   lifeVars, cbVars, ringVars, cmdVars, ghostVars>>

\* stop() set the stop event and cancelled the I/O, so a pending write ends too.
SenderExits ==
    /\ spc \in {"idle", "writing"} /\ stopping
    /\ spc' = "exited"
    /\ UNCHANGED <<seq, out, held, heldClks, gapSeqs, foldedMax, earlyGap, lifeVars, cbVars, ringVars,
                   clientVars, cmdVars, ghostVars>>

\* ---- the event client ----

ClientConnects ==
    /\ listening /\ ~connected /\ cgen < MaxConnects /\ ~stopping
    /\ connected' = TRUE /\ listening' = FALSE /\ cgen' = cgen + 1 /\ got' = <<>>
    /\ UNCHANGED <<greeted, helloSeq, lifeVars, cbVars, ringVars, sendVars, cmdVars, ghostVars>>

ClientDies ==
    /\ connected /\ connected' = FALSE
    /\ UNCHANGED <<listening, greeted, cgen, helloSeq, got, lifeVars, cbVars, ringVars, sendVars, cmdVars,
                   ghostVars>>

\* ---- Update() (host threads) ----

TouchBridge == touchedFreed' = (touchedFreed \/ freed)

Leave(t) == tick' = [tick EXCEPT ![t] = "out"]

\* One atomic shared_ptr load from the static slot; an empty slot returns at once.
\* With HostFence this is also ticksIn++ (the reference count of Update calls stands in for it).
UpdateEnters(t) ==
    /\ tick[t] = "out" /\ updates < MaxUpdates /\ ~shutDone
    /\ Overlap \/ \A u \in Ticks : tick[u] = "out"
    /\ updates' = updates + 1
    /\ IF slot THEN tick' = [tick EXCEPT ![t] = "entered"] ELSE UNCHANGED tick
    /\ UNCHANGED <<pipe, job, queued, verb, lifeVars, cbVars, ringVars, sendVars, clientVars, ghostVars>>

\* tick(): lock the bridge mutex and swap the queue out. HostFence: return if stopping.
TakeQueue(t) ==
    /\ tick[t] = "entered" /\ TouchBridge
    /\ IF queued /\ ~(HostFence /\ stopping)
         THEN queued' = FALSE /\ tick' = [tick EXCEPT ![t] = "claiming"]
         ELSE UNCHANGED queued /\ Leave(t)
    /\ UNCHANGED <<pipe, job, verb, updates, lifeVars, cbVars, ringVars, sendVars, clientVars, stringAfterRelease>>

ClaimJob(t) ==
    /\ tick[t] = "claiming"
    /\ IF job = "Pending"
         THEN job' = "Running" /\ verb' = "running" /\ tick' = [tick EXCEPT ![t] = "inVerb"]
         ELSE UNCHANGED <<job, verb>> /\ Leave(t)
    /\ UNCHANGED <<pipe, queued, updates, lifeVars, cbVars, ringVars, sendVars, clientVars, ghostVars>>

\* The verb calls host suites and the string suite, then returns.
VerbReturns(t) ==
    /\ tick[t] = "inVerb" /\ verb = "running"
    /\ verb' = "returned" /\ tick' = [tick EXCEPT ![t] = "marking"]
    /\ TouchStrings
    /\ UNCHANGED <<pipe, job, queued, updates, lifeVars, cbVars, ringVars, sendVars, clientVars, touchedFreed>>

VerbHangs ==
    /\ verb = "running" /\ verb' = "hung"
    /\ UNCHANGED <<pipe, job, queued, tick, updates, lifeVars, cbVars, ringVars, sendVars, clientVars, ghostVars>>

MarkDone(t) ==
    /\ tick[t] = "marking" /\ TouchBridge
    /\ job' = "Done" /\ tick' = [tick EXCEPT ![t] = "notifying"]
    /\ UNCHANGED <<pipe, queued, verb, updates, lifeVars, cbVars, ringVars, sendVars, clientVars, stringAfterRelease>>

Notify(t) ==
    /\ tick[t] = "notifying" /\ TouchBridge /\ Leave(t)
    /\ UNCHANGED <<pipe, job, queued, verb, updates, lifeVars, cbVars, ringVars, sendVars, clientVars,
                   stringAfterRelease>>

\* ---- the command pipe thread (F2) ----

Request ==
    /\ pipe = "idle" /\ job = "none" /\ ~stopping
    /\ pipe' = "waiting" /\ job' = "Pending" /\ queued' = TRUE
    /\ UNCHANGED <<verb, tick, updates, lifeVars, cbVars, ringVars, sendVars, clientVars, ghostVars>>

\* The timed wait ends: done, or the deadline (or stop) with Pending -> Expired by CAS, or the
\* deadline with the job Running: F2 answers still_running.
WaitEnds ==
    /\ pipe = "waiting"
    /\ CASE job = "Done"    -> pipe' = "replied" /\ UNCHANGED job
         [] job = "Pending" -> pipe' = "replied" /\ job' = "Expired"
         [] job = "Running" -> /\ pipe' = IF Mut = "NoDeadline" THEN "waitingNoDeadline" ELSE "replied"
                               /\ UNCHANGED job
    /\ UNCHANGED <<queued, verb, tick, updates, lifeVars, cbVars, ringVars, sendVars, clientVars, ghostVars>>

NoDeadlineWaitEnds ==
    /\ pipe = "waitingNoDeadline" /\ job = "Done" /\ pipe' = "replied"
    /\ UNCHANGED <<job, queued, verb, tick, updates, lifeVars, cbVars, ringVars, sendVars, clientVars, ghostVars>>

PipeExits ==
    /\ pipe \in {"idle", "replied"} /\ stopping /\ pipe' = "exited"
    /\ UNCHANGED <<job, queued, verb, tick, updates, lifeVars, cbVars, ringVars, sendVars, clientVars, ghostVars>>

\* ---- Disconnect -> stop(), then Shutdown ----

StopBegins ==
    /\ life = "live" /\ dpc = "none"
    /\ dpc' = "fencing" /\ accepting' = FALSE
    /\ UNCHANGED <<life, inflight, fenceExpired, leakHost, stopping, slot, freed, hostGone, stringsGone,
                   shutDone, cbVars, ringVars, sendVars, clientVars, cmdVars, ghostVars>>

FenceDone ==
    /\ dpc = "fencing" /\ inflight = 0 /\ dpc' = "halting"
    /\ UNCHANGED <<life, accepting, inflight, fenceExpired, leakHost, stopping, slot, freed, hostGone,
                   stringsGone, shutDone, cbVars, ringVars, sendVars, clientVars, cmdVars, ghostVars>>

\* The 1 s bound passes with callbacks still inside.
FenceTimesOut ==
    /\ dpc = "fencing" /\ inflight > 0 /\ Mut # "UnboundedFence"
    /\ dpc' = "halting" /\ fenceExpired' = TRUE
    /\ UNCHANGED <<life, accepting, inflight, leakHost, stopping, slot, freed, hostGone,
                   stringsGone, shutDone, cbVars, ringVars, sendVars, clientVars, cmdVars, ghostVars>>

\* Set stop, signal the stop event, CancelIoEx.
Halt ==
    /\ dpc = "halting" /\ dpc' = "joinSender" /\ stopping' = TRUE
    /\ UNCHANGED <<life, accepting, inflight, fenceExpired, leakHost, slot, freed, hostGone,
                   stringsGone, shutDone, cbVars, ringVars, sendVars, clientVars, cmdVars, ghostVars>>

JoinSender ==
    /\ dpc = "joinSender" /\ spc = "exited" /\ dpc' = "joinPipe"
    /\ UNCHANGED <<life, accepting, inflight, fenceExpired, leakHost, stopping, slot, freed, hostGone,
                   stringsGone, shutDone, cbVars, ringVars, sendVars, clientVars, cmdVars, ghostVars>>

JoinPipe ==
    /\ dpc = "joinPipe" /\ pipe = "exited"
    /\ dpc' = IF HostFence THEN "tickFence" ELSE "releasing"
    /\ UNCHANGED <<life, accepting, inflight, fenceExpired, leakHost, stopping, slot, freed, hostGone,
                   stringsGone, shutDone, cbVars, ringVars, sendVars, clientVars, cmdVars, ghostVars>>

\* HostFence: wait at most a bound for Update() calls in flight to leave.
TickFenceDone ==
    /\ dpc = "tickFence" /\ TicksIn = 0 /\ dpc' = "releasing"
    /\ UNCHANGED <<life, accepting, inflight, fenceExpired, leakHost, stopping, slot, freed, hostGone,
                   stringsGone, shutDone, cbVars, ringVars, sendVars, clientVars, cmdVars, ghostVars>>

TickFenceTimesOut ==
    /\ dpc = "tickFence" /\ TicksIn > 0
    /\ dpc' = "releasing" /\ leakHost' = TRUE /\ fenceExpired' = TRUE
    /\ UNCHANGED <<life, accepting, inflight, stopping, slot, freed, hostGone,
                   stringsGone, shutDone, cbVars, ringVars, sendVars, clientVars, cmdVars, ghostVars>>

\* host.release() (skipped if leakHost) and queue.clear().
Release ==
    /\ dpc = "releasing" /\ dpc' = "clearing"
    /\ hostGone' = ~leakHost /\ queued' = FALSE
    /\ UNCHANGED <<life, accepting, inflight, fenceExpired, leakHost, stopping, slot, freed,
                   stringsGone, shutDone, cbVars, ringVars, sendVars, clientVars, pipe, job, verb, tick,
                   updates, ghostVars>>

\* Disconnect clears the static slot and returns; the last holder frees. FreeEarly frees here.
ClearSlot ==
    /\ dpc = "clearing" /\ dpc' = "returned" /\ slot' = FALSE
    /\ freed' = (Mut = "FreeEarly")
    /\ UNCHANGED <<life, accepting, inflight, fenceExpired, leakHost, stopping, hostGone,
                   stringsGone, shutDone, cbVars, ringVars, sendVars, clientVars, cmdVars, ghostVars>>

LastHolderFrees ==
    /\ dpc = "returned" /\ ~slot /\ TicksIn = 0 /\ ~freed /\ freed' = TRUE
    /\ UNCHANGED <<life, dpc, accepting, inflight, fenceExpired, leakHost, stopping, slot, hostGone,
                   stringsGone, shutDone, cbVars, ringVars, sendVars, clientVars, cmdVars, ghostVars>>

\* Shutdown (after Disconnect, or after a failed connect): release the string suite unless a
\* fence expired.
Shutdown ==
    /\ ~shutDone /\ (dpc = "returned" \/ life = "failed")
    /\ shutDone' = TRUE
    /\ stringsGone' = (Mut = "ReleaseStrings" \/ ~fenceExpired)
    /\ UNCHANGED <<life, dpc, accepting, inflight, fenceExpired, leakHost, stopping, slot, freed, hostGone,
                   cbVars, ringVars, sendVars, clientVars, cmdVars, ghostVars>>

Moves ==
    \/ StartFails \/ StartSpawns \/ StartAccepts
    \/ \E w \in Writers : Fire(w) \/ CallbackStep(w) \/ CopyHangs(w)
    \/ Drain \/ FoldTake \/ FoldCheck \/ Greet \/ WriteDone \/ Kick \/ Relisten \/ SenderExits
    \/ ClientConnects \/ ClientDies
    \/ \E t \in Ticks : UpdateEnters(t) \/ TakeQueue(t) \/ ClaimJob(t) \/ VerbReturns(t)
                        \/ MarkDone(t) \/ Notify(t)
    \/ VerbHangs \/ Request \/ WaitEnds \/ NoDeadlineWaitEnds \/ PipeExits
    \/ StopBegins \/ FenceDone \/ FenceTimesOut \/ Halt \/ JoinSender \/ JoinPipe
    \/ TickFenceDone \/ TickFenceTimesOut \/ Release \/ ClearSlot \/ LastHolderFrees \/ Shutdown

Settled == ~ENABLED Moves /\ UNCHANGED vars

Next == Moves \/ Settled

Spec == Init /\ [][Next]_vars

\* ---- rules ----

TypeOK ==
    /\ inflight \in Nat /\ dropped \in Nat
    /\ tail - head <= RingSize
    /\ spc \in {"none", "idle", "writing", "folding", "exited"}

\* 1. A callback never waits on another thread: whenever it is inside our code, its next step is
\*    enabled. ("hung" is the host's own call never returning.)
CallbackNeverBlocks ==
    \A w \in Writers : wpc[w] \notin {"idle", "hung"} => ENABLED CallbackStep(w)

\* 2. The client never receives a seq twice within one connection.
NoRepeatInConnection == \A i, j \in DOMAIN got : i # j => got[i] # got[j]

\* 3. Seqs arrive in increasing order.
InOrder == \A i, j \in DOMAIN got : i < j => got[i] < got[j]

\* 4. Every seq the client skips (from hello on) is a reported drop.
Seen == <<helloSeq>> \o got
GapsReported ==
    \A i \in 1..(Len(Seen) - 1) : \A x \in (Seen[i] + 1)..(Seen[i + 1] - 1) : x \in gapSeqs

\* 5. No thread uses the bridge after it is freed, and the host suites are never released while a
\*    verb is still inside the host.
NoUseAfterFree == ~touchedFreed /\ ~(hostGone /\ verb \in {"running", "hung"})

\* 6. No string-suite call (callback copy or verb) after Shutdown released the suite.
NoStringAfterRelease == ~stringAfterRelease

\* 7. Disconnect never waits on a thread that will never come back.
DisconnectStuck ==
    \/ dpc = "fencing" /\ ~ENABLED (FenceDone \/ FenceTimesOut) /\ \E w \in Writers : wpc[w] = "hung"
    \/ dpc = "joinPipe" /\ pipe = "waitingNoDeadline" /\ verb = "hung"
    \/ dpc = "tickFence" /\ ~ENABLED (TickFenceDone \/ TickFenceTimesOut) /\ verb = "hung"
DisconnectReturns == ~DisconnectStuck

\* 8. The command pipe thread never waits, with no deadline, on a verb that never returns.
PipeThreadEnds == ~(pipe = "waitingNoDeadline" /\ verb = "hung")

\* Extra (own cfg): a gap never comes before an event that was claimed before the loss, so a
\* client that re-reads at the gap is not overwritten by an older event after it.
DropNotEarly == ~earlyGap
====
