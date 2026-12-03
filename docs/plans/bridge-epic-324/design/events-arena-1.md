# Bridge events: second named pipe + static lock-free ring

## Transport
A second pipe, `\\.\pipe\CutDeckNativeEvents`: duplex, overlapped, 1 instance, `FIRST_PIPE_INSTANCE`, `REJECT_REMOTE_CLIENTS`, 64 KB out buffer. JSON lines out. Why: the client's blocking `readline()` is the wake (zero polling on both sides), the OS reports client death, and the pipe code already passed the live gate. No dependency.

## Ring
- **Storage:** one process-lifetime static array, 1024 fixed 64-byte POD slots, bounded multi-producer/single-consumer queue (per-slot sequence, CAS on the enqueue index). Static because `Disconnect` resets the Bridge while pool threads may still be inside `SetTimeDisplay`: callbacks never touch the Instance.
- **Writers:** every plugin-side callback, on whatever thread. Body: `inflight++`, check a static `accepting` flag, fill a slot (kind, `QueryPerformanceCounter`, ints/float), publish, `if (!signaled.exchange(true)) SetEvent(wake)`, `inflight--`. `wake` is static too, never closed. No heap, no mutex, no `trace()`, `noexcept`, always returns `kSPNoError`.
- **Strings:** `SetTimeDisplay` copies its `ADOBESDK_String` with `CopyToUTF8String` into a 40-byte field in the slot; the pointer is valid only during the call. Probe d did this live. Too long: empty plus `truncated`. It is the one SDK call outside `Update()`; the harness's `offThread` check exempts only it. Lumetri `ParameterValueChanged` and `MenuValueChanged` (never seen live) copy nothing and emit `lumetri.all`.
- **Overflow: drop-newest**, counted in an atomic `dropped`. Drop-oldest makes producers move the consumer's index; either way the remedy is a re-read.
- **Coalesce:** in one drained batch, adjacent `transport.time` events collapse to the last. Edges never coalesce.
- **Seq:** stamped by the sender after coalescing, single writer: `seq += 1 + dropped.exchange(0)`. A jump means real loss only. `epoch` (`pid-connectTick`) changes when Premiere or the surface restarts.

## Sender thread
One new plugin thread, not the command thread (it parks in `answer()` up to 30 s, and its pipe serves one call per client). It waits on `{wake, client-connected, read-completed, write-completed, stop}`, drains the ring, builds JSON and writes. `Update()` plays no part, so its unproven overlap does not matter. With no client it still drains, updates a transport cache (time, play, stop, record), advances seq and discards, so the ring never fills. A pending read completes with `ERROR_BROKEN_PIPE` when the client dies, so an idle dead client frees the instance with no heartbeat.

## Reconnect
No replay, no resume: the plugin keeps no history, and state is re-readable. A new client gets `hello` (epoch, current seq, cached transport state, null where never seen), then live events. On `hello`, a seq jump or a new epoch, the client re-reads through the command pipe (`transport.get`, `mixer.list/get`, `lumetri.get`). Events carry absolute values in FIFO order, so a stale event applied after the re-read is followed by the event that corrects it, except after the plugin's own writes, which fire none: re-read after writing. While the pipe is absent the client retries `WaitNamedPipe` each second (presence only).

## Schema (`t` = ms since epoch start, taken in the callback)
```json
{"ev":"hello","epoch":"5116-235956000","seq":41,"version":"0.2.0","state":{"play":false,"stop":true,"record":null,"mode":2,"time":"00:00:05:12"}}
{"seq":42,"t":1034.2,"ev":"transport.time","mode":2,"time":"00:00:05:13"}
{"seq":43,"t":1050.9,"ev":"transport.state","name":"play","on":true}
{"seq":44,"t":2210.0,"ev":"mixer.state","channel":12,"state":"mute","on":true}
{"seq":45,"t":2300.1,"ev":"lumetri.all"}
```
Also `mixer.config {channel, selector}`, `mixer.count {count}`, `mixer.selection`, `mixer.automation {channel, mode}`, `mixer.component {channel, component, parameter, value}`, `lumetri.mode {mode}`. Limits (probe d): Lumetri sends no values, so `lumetri.all` means re-read; the header has no fader-value callback.

## Failure modes
| Case | Behaviour |
|---|---|
| Client absent | Sender drains and discards. |
| Slow client | The 64 KB buffer absorbs about 20 s. A write pending over 2 s: `CancelIoEx`, disconnect. The client reconnects, gets `hello`, re-reads. |
| Ring full | Drop-newest, seq gap, client re-reads. Counters (`sent`, `dropped`, `kicked`) in `host.info`. |
| Premiere quits mid-send | `stop()` clears `accepting`, waits up to 1 s for `inflight == 0`, cancels I/O, joins the sender, then releases suites. If the wait expires it traces and leaks the string suite instead of releasing it. Late callbacks return at once. |
| Two clients | The second gets `busy` and takes nothing from the first. The helper is the one subscriber and fans out. |

## Tests
**Harness** (`ProbeHost.cpp` already holds the plugin's registered suites and refs): fire `SetTimeDisplay` from 9 threads plus edges from the host thread: no client; a reading client (seq contiguous, per-thread order kept, every edge delivered); a connected client that never reads (kicked at 2 s, reconnect gets `hello`); a flood past 1024 (seq gap equals `dropped`). Each asserts callback time under 1 ms. Then `Disconnect`, `DeletePluginInstance` and `Shutdown` while the 9 threads fire and a write is pending: no string-suite call after release, join under 1 s. Also: idle client killed, a second client. Python: a new `native_bridge.events()` against serve mode.

**Live** (copied project): play 10 s; time-event count against frame count, seq contiguous. Stop reading during playback: the tick stays near p95 11.3 ms; the client is kicked. Quit Premiere with a stalled subscriber: it exits and the lifecycle log shows `disconnect`.

## Rejected
- **Shared-memory ring:** the client needs a named event to wake without polling, plus a cross-process layout, torn-read handling and its own death detection.
- **ZeroMQ PUB:** a new library and its I/O threads inside Premiere; PUB drops silently and does not announce a subscriber, so no gap signal and no `hello`.
- **Mutex + deque:** can park the UI thread behind a preempted drainer.
- **Send from `Update()`:** pipe I/O on Premiere's pool threads.

**Rationale:** only the pipe gives wake, death detection and ordering from the OS, with code already proven live. Shared memory and ZeroMQ each lose one of those.
