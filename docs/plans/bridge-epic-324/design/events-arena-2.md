# CutDeck Bridge live events: design note (arena-2)

## Transport: second named pipe, outbound only
`\\.\pipe\CutDeckNative.events`: `PIPE_ACCESS_OUTBOUND | FILE_FLAG_OVERLAPPED | FIRST_PIPE_INSTANCE`, `REJECT_REMOTE_CLIENTS`, 1 instance, 64 KB buffer. No dependency, reuses `Bridge`'s proven overlapped I/O, and the OS reports disconnects to both sides.

## Callback path: never blocks
Each transport, mixer and Lumetri callback calls `push()` inside `try/catch(...)` and returns `kSPNoError`. It allocates nothing, takes no mutex and never calls `trace()`.

One SDK call runs off the `Update` thread: `CopyToUTF8String` into a stack buffer, because an `ADOBESDK_String` is only valid during the callback. probe_d did this live. The README invariant becomes "every SDK call is inside `Update`, except copies of callback string arguments".

## Ring
- **Structure:** a bounded MPSC ring, Vyukov style, of 1024 cells × 128 B. Any Premiere thread writes; one sender thread reads.
- **Overflow:** drop-newest at the producer, which adds 1 to an atomic `lost[kind]`. An MPSC ring cannot drop the oldest without the consumer.
- **Coalescing:** the sender merges latest-value kinds: time, mixer state per (channel, index), component parameter, and the Lumetri dirty flag. It never merges play/stop/record edges. If any edge was lost, `gap` carries `resync:true`.
- **Sequence number:** the sender assigns `seq` when it writes a line, so producers cannot race on order. It is contiguous per session and continues across connections. Every loss is an explicit `gap` line, and every merge a `coalesced:n` field.
- **Sizing:** 1024 cells hold about 8 s at 120/s. probe_d's "play 5s" saw 28 `SetTimeDisplay` on 6 threads; grounding says about 1 per frame on 9 threads.

## Sender thread
A dedicated thread drains the ring. Producers wake it with `SetEvent`, which does not block. It waits on `{ringEvent, ioEvent, stopEvent}`: every wait includes `stopEvent`, so `join()` is bounded.

While a write is pending, the thread drains the ring into a coalescing outbox, then writes the outbox as one batch. It keeps a mirror of transport state, the last time string and the Lumetri mode. With no client it updates only the mirror.

Callbacks and `Update()` never write.

## Reconnect
A new client first gets `hello`: the session id (pid plus start QPC), the current `seq`, and the mirror snapshot. No replay from a `seq`: old time ticks are worthless and edges are in the snapshot.

The mixer is left out: the plugin's own `mixer.set` fires no callback (probe_d), so a callback-fed mirror goes stale. The client reads mixer and Lumetri through the command pipe after `hello`, after `lumetri.changed`, and after a `resync`. A new session id means a plugin restart.

## Schema (one JSON line each; enums are raw header ints)
```json
{"ev":"hello","session":"5116-91d2","seq":0,"proto":1,"state":{"play":false,"time":"00:00:05:01","time_mode":2,"lumetri_mode":1}}
{"ev":"transport.time","seq":41,"t_us":5021733,"mode":2,"display":"00:00:05:01","coalesced":2}
{"ev":"transport.state","seq":42,"which":"play","on":true}
{"ev":"mixer.channel_state","seq":43,"channel":12,"index":0,"on":true}
{"ev":"lumetri.mode","seq":45,"mode":1}
{"ev":"lumetri.changed","seq":46}
{"ev":"gap","seq":47,"lost":{"transport.time":17},"resync":false}
```
Time is a display string, not ticks. `lumetri.changed` (from `AllChanged`) carries no values, and `ParameterValueChanged` was never seen live.

## Failure modes
| Case | Behaviour |
|---|---|
| Client absent | `ConnectNamedPipe` stays pending; only the mirror updates |
| Slow client | The outbox coalesces. The sender disconnects when edges pass 256 or a write pends for more than 2 s. Producers are untouched |
| Premiere quits mid-send | Teardown fence below; the client sees EOF and reconnects with `WaitNamedPipe` backoff |
| Two clients | The second gets `ERROR_PIPE_BUSY`, raised as `busy`. The helper is the single subscriber and fans out over ws:7891 |
| Ring full | Drop-newest, then `gap` |

**Teardown fence.** The ring and an `active` counter are module statics that outlive `Bridge`. A producer adds 1 to `active`, checks `accepting`, pushes, then subtracts 1. `stop()` runs these steps in order:
1. Clear `accepting`.
2. Spin until `active` is 0; producers are wait-free, so this takes microseconds.
3. Set `stopEvent` and call `CancelIoEx`.
4. Join the sender.
5. Release the suites.

## Testing
**ProbeHost**, new `events` scenario:
- 9 threads call the plugin's `SetTimeDisplay` 2000 times each while the host thread ticks. The harness builds its strings directly, because `allocate` counts as `offThread`.
- The client checks that `seq` is contiguous, that the last `display` is the final value, and that callback p99 is under 20 µs.
- A stalled client must produce coalescing and `gap` lines with unchanged callback latency.
- Also: absent client, reconnect `hello`, second client busy, `stop()` under 100 ms with a write pending.

**Live** (verify-cutdeck, scratch project):
- Play for 5 s and compare `transport.time` counts with probe_d. Stop must give `transport.state`.
- Mute with the Audio Track Mixer button, not `native mixer.set` (which fires no callback); it must give `mixer.channel_state`.
- A Lumetri delta must give `lumetri.changed`.
- With a stalled client, idle tick p50 must stay near 10.35 ms.

## Rejected
- **Shared-memory ring:** a named event can wake the reader, but there is no disconnect or liveness signal, Python needs a seqlock torn-read protocol, and zero-copy gains nothing below 200 small events/s.
- **ZeroMQ PUB:** a new dependency whose threads would run inside Premiere. It drops silently with no sequence number, which a single local subscriber doesn't need.
- **Events on the command pipe:** a single instance, so a long-lived subscriber starves commands.

## Rationale
Callbacks only copy and enqueue; all I/O runs on our own thread, bounded by `stopEvent`; gaps are explicit and reconnects resync from a snapshot. Shared memory was rejected because it gives no disconnect signal, ZeroMQ because it puts foreign threads in Premiere and drops silently, and the command pipe because a subscriber would starve commands.
