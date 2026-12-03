---- MODULE EventRing ----
\* CutDeck Bridge v0.2 event stream: host callbacks append to a bounded ring (drop-oldest),
\* one sender thread copies events out and writes them to at most one event client, which
\* can disconnect mid-send, reconnect, and resume from the next seq it wants. Disconnect
\* (plugin shutdown) can run while callbacks and the sender are active.
\*
\* Fixed = FALSE is the obvious first draft. Each choice below is one a C++ author reaches
\* for first; Fixed = TRUE is the replacement.
\*   D1  draft: the sender holds the ring lock while it writes the batch to the pipe.
\*       fix:   copy the batch under the lock, release it, then write.
\*   D2  draft: a callback takes its seq with an atomic fetch_add, then locks and appends.
\*       fix:   take the seq and append in the same critical section.
\*   D3  draft: when the ring has moved past the cursor (drop-oldest, or a resume from an
\*              old seq), the sender jumps to what is there.
\*       fix:   it first sends "dropped cursor..oldest-1".
\*   D4  draft: a callback checks instance->bridge, then uses the raw pointer; Disconnect
\*              frees the bridge after joining the sender.
\*       fix:   the callback takes a reference with one atomic shared_ptr load; the last
\*              reference holder frees.
\*   D5  draft: another thread accepts clients on the single event pipe instance while the
\*              sender still has a batch in flight, so the rest of the batch lands on the
\*              new client.
\*       fix:   the sender thread owns the pipe instance: it disconnects and listens again
\*              (DisconnectNamedPipe, ConnectNamedPipe) only when it has no batch, so a new
\*              client cannot attach mid-batch.
EXTENDS Naturals, Sequences, FiniteSets

CONSTANTS Fixed, Writers, RingSize, MaxEvents, MaxConnects

VARIABLES
    wpc,        \* wpc[w]: idle, entered, allocated
    mySeq,      \* D2 draft: the seq a callback took before it appends
    fired,      \* callbacks fired so far (bounds the model)
    nextSeq,    \* next seq to hand out
    ring,       \* seqs held, oldest first
    drops,      \* events dropped by drop-oldest
    senderHolds,\* the sender holds the ring lock
    spc,        \* sender: idle, sending, exited
    sgen,       \* the connection the sender serves
    cursor,     \* next seq the sender owes that connection
    batch,      \* messages copied out, not yet written: <<"ev", s, s>> or <<"drop", lo, hi>>
    listening,  \* fix D5: the sender has the pipe instance listening for a client
    connected,  \* an event client is connected
    gen,        \* connections made so far
    have,       \* client: highest seq it holds or was told is dropped (survives reconnects)
    resume,     \* client: the seq it asked to resume from on this connection
    got,        \* client: event seqs received on this connection, in order
    told,       \* client: seqs reported dropped on this connection
    shut,       \* Disconnect: live, joining, returned, gone
    dropped,    \* instance->bridge is null
    refs,       \* fix D4: references held by running callbacks
    freed,      \* the bridge (ring included) is freed
    touchedFreed \* ghost: a callback used the ring after it was freed

vars == <<wpc, mySeq, fired, nextSeq, ring, drops, senderHolds, spc, sgen, cursor, batch,
          listening, connected, gen, have, resume, got, told, shut, dropped, refs, freed, touchedFreed>>
writerVars == <<wpc, mySeq, fired, nextSeq, ring, drops, refs, touchedFreed>>
senderVars == <<senderHolds, spc, sgen, cursor, batch, listening>>
clientVars == <<connected, gen, have, resume, got, told>>
shutVars == <<shut, dropped, freed>>

Max(a, b) == IF a > b THEN a ELSE b
Range(s) == {s[i] : i \in DOMAIN s}
Seqs(msgs) == {m[2] : m \in {x \in Range(msgs) : x[1] = "ev"}}

Init ==
    /\ wpc = [w \in Writers |-> "idle"] /\ mySeq = [w \in Writers |-> 0]
    /\ fired = 0 /\ nextSeq = 1 /\ ring = <<>> /\ drops = 0
    /\ senderHolds = FALSE /\ spc = "idle" /\ sgen = 0 /\ cursor = 1 /\ batch = <<>>
    /\ listening = TRUE /\ connected = FALSE /\ gen = 0 /\ have = 0 /\ resume = 1 /\ got = <<>> /\ told = {}
    /\ shut = "live" /\ dropped = FALSE /\ refs = 0 /\ freed = FALSE /\ touchedFreed = FALSE

\* Drop-oldest: when the ring is full, the oldest goes and the drop count grows.
Push(s) ==
    IF Len(ring) = RingSize
      THEN ring' = Append(Tail(ring), s) /\ drops' = drops + 1
      ELSE ring' = Append(ring, s) /\ UNCHANGED drops

\* ---- callbacks (Premiere's UI thread and pool threads) ----

\* Draft: if (instance->bridge) ... Fix D4: one atomic shared_ptr load that takes a reference.
CallbackFires(w) ==
    /\ wpc[w] = "idle" /\ fired < MaxEvents
    /\ fired' = fired + 1
    /\ IF dropped
         THEN UNCHANGED <<wpc, refs>>
         ELSE wpc' = [wpc EXCEPT ![w] = "entered"] /\ refs' = IF Fixed THEN refs + 1 ELSE refs
    /\ UNCHANGED <<mySeq, nextSeq, ring, drops, touchedFreed>>
    /\ UNCHANGED <<senderVars, clientVars, shutVars>>

\* D2 draft: seq = nextSeq.fetch_add(1), outside the lock.
CallbackTakesSeq(w) ==
    /\ ~Fixed /\ wpc[w] = "entered"
    /\ mySeq' = [mySeq EXCEPT ![w] = nextSeq] /\ nextSeq' = nextSeq + 1
    /\ wpc' = [wpc EXCEPT ![w] = "allocated"]
    /\ touchedFreed' = (touchedFreed \/ freed)
    /\ UNCHANGED <<fired, ring, drops, refs, senderVars, clientVars, shutVars>>

\* Lock, append, unlock. The fix also takes the seq here and then drops its reference.
CallbackAppends(w) ==
    /\ ~senderHolds
    /\ IF Fixed
         THEN /\ wpc[w] = "entered"
              /\ Push(nextSeq) /\ nextSeq' = nextSeq + 1 /\ refs' = refs - 1
              /\ UNCHANGED mySeq
         ELSE /\ wpc[w] = "allocated"
              /\ Push(mySeq[w]) /\ mySeq' = [mySeq EXCEPT ![w] = 0]
              /\ UNCHANGED <<nextSeq, refs>>
    /\ wpc' = [wpc EXCEPT ![w] = "idle"]
    /\ touchedFreed' = (touchedFreed \/ freed)
    /\ UNCHANGED <<fired, senderVars, clientVars, shutVars>>

\* ---- the sender thread ----

\* The sender picks up a new connection and its resume point.
SenderTakesClient ==
    /\ spc = "idle" /\ connected /\ sgen # gen /\ ~dropped
    /\ sgen' = gen /\ cursor' = resume
    /\ UNCHANGED <<senderHolds, spc, batch, listening, writerVars, clientVars, shutVars>>

\* Under the ring lock, copy what this connection is owed.
EventsOwed == SelectSeq(ring, LAMBDA s : s >= cursor)
DropOwed == IF Fixed /\ ring # <<>> /\ Head(ring) > cursor
              THEN <<<<"drop", cursor, Head(ring) - 1>>>> ELSE <<>>
Owed == DropOwed \o [i \in 1..Len(EventsOwed) |-> <<"ev", EventsOwed[i], EventsOwed[i]>>]

SenderCopies ==
    /\ spc = "idle" /\ connected /\ sgen = gen /\ ~dropped /\ ~senderHolds
    /\ Owed # <<>>
    /\ batch' = Owed
    /\ cursor' = 1 + CHOOSE top \in {m[3] : m \in Range(Owed)} : \A m \in Range(Owed) : m[3] <= top
    /\ senderHolds' = ~Fixed            \* D1 draft keeps the lock across the writes
    /\ spc' = "sending"
    /\ UNCHANGED <<sgen, listening, writerVars, clientVars, shutVars>>

Finish == IF batch' = <<>> THEN spc' = "idle" /\ senderHolds' = FALSE
                           ELSE UNCHANGED <<spc, senderHolds>>

\* The client reads one message: whichever client is on the pipe instance now.
SenderWrites ==
    /\ spc = "sending" /\ connected /\ ~dropped
    /\ LET m == Head(batch) IN
         IF m[1] = "ev"
           THEN got' = Append(got, m[2]) /\ have' = Max(have, m[2]) /\ UNCHANGED told
           ELSE told' = told \cup (m[2]..m[3]) /\ have' = Max(have, m[3]) /\ UNCHANGED got
    /\ batch' = Tail(batch)
    /\ Finish
    /\ UNCHANGED <<sgen, cursor, listening, connected, gen, resume, writerVars, shutVars>>

\* The write fails (the client is gone) or shutdown cancels it.
SenderAborts ==
    /\ spc = "sending"
    /\ ~connected \/ dropped
    /\ batch' = <<>> /\ spc' = "idle" /\ senderHolds' = FALSE
    /\ UNCHANGED <<sgen, cursor, listening, writerVars, clientVars, shutVars>>

\* Fix D5: with no batch and no client, the sender disconnects the instance and listens again.
SenderListens ==
    /\ Fixed /\ spc = "idle" /\ ~connected /\ ~listening /\ ~dropped
    /\ listening' = TRUE
    /\ UNCHANGED <<senderHolds, spc, sgen, cursor, batch, writerVars, clientVars, shutVars>>

SenderExits ==
    /\ spc = "idle" /\ dropped
    /\ spc' = "exited"
    /\ UNCHANGED <<senderHolds, sgen, cursor, batch, listening, writerVars, clientVars, shutVars>>

\* ---- the event client ----

ClientConnects ==
    /\ ~connected /\ gen < MaxConnects /\ shut = "live"
    /\ Fixed => listening
    /\ listening' = FALSE /\ connected' = TRUE /\ gen' = gen + 1
    /\ resume' = have + 1 /\ got' = <<>> /\ told' = {}
    /\ UNCHANGED <<have, senderHolds, spc, sgen, cursor, batch, writerVars, shutVars>>

ClientDisconnects ==
    /\ connected /\ connected' = FALSE
    /\ UNCHANGED <<gen, have, resume, got, told, writerVars, senderVars, shutVars>>

\* ---- Disconnect (plugin shutdown) ----

ShutdownBegins ==
    /\ shut = "live" /\ shut' = "joining" /\ dropped' = TRUE
    /\ UNCHANGED <<freed, writerVars, senderVars, clientVars>>

ShutdownJoinsSender ==
    /\ shut = "joining" /\ spc = "exited" /\ shut' = "returned"
    /\ UNCHANGED <<dropped, freed, writerVars, senderVars, clientVars>>

\* Draft: freed as Disconnect returns. Fix D4: by the last reference holder.
RingFreed ==
    /\ shut = "returned" /\ (Fixed => refs = 0)
    /\ shut' = "gone" /\ freed' = TRUE
    /\ UNCHANGED <<dropped, writerVars, senderVars, clientVars>>

Moves ==
    \/ \E w \in Writers : CallbackFires(w) \/ CallbackTakesSeq(w) \/ CallbackAppends(w)
    \/ SenderTakesClient \/ SenderCopies \/ SenderWrites \/ SenderAborts \/ SenderListens
    \/ SenderExits
    \/ ClientConnects \/ ClientDisconnects
    \/ ShutdownBegins \/ ShutdownJoinsSender \/ RingFreed

Settled == ~ENABLED Moves /\ UNCHANGED vars

Next == Moves \/ Settled

Spec == Init /\ [][Next]_vars

\* ---- rules ----

TypeOK ==
    /\ wpc \in [Writers -> {"idle", "entered", "allocated"}]
    /\ Len(ring) <= RingSize
    /\ spc \in {"idle", "sending", "exited"}
    /\ shut \in {"live", "joining", "returned", "gone"}

\* A callback never waits for the ring lock while the sender holds it across a pipe write.
WantsLock(w) == IF Fixed THEN wpc[w] = "entered" ELSE wpc[w] = "allocated"
CallbackNeverBlocks == ~\E w \in Writers : WantsLock(w) /\ senderHolds

\* The client never receives a seq twice within one connection.
NoRepeatInConnection == \A i, j \in DOMAIN got : i # j => got[i] # got[j]

\* The client never receives a seq lower than one it already got on this connection.
InOrder == \A i, j \in DOMAIN got : i < j /\ got[i] # got[j] => got[i] < got[j]

\* Every seq from the resume point up to the highest one received was received or reported
\* dropped on this connection.
HighestGot == IF got = <<>> THEN resume - 1 ELSE CHOOSE s \in Range(got) : \A t \in Range(got) : t <= s
GapsReported == \A s \in resume..HighestGot : s \in Range(got) \cup told

\* No callback uses the ring after it is freed.
NoUseAfterFree == ~touchedFreed
====
