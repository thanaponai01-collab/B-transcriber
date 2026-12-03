# Arena judge: Bridge v0.2 event transport

Against the code: `disconnect()` (786) and `shutdown()` (847) both reach `stop()`, the Instance outlives Disconnect, and `shutdown()` releases `strings` at line 852. ProbeHost already keeps the plugin's registered tables (`registered<>`, line 370).

## Scores (1-5)
| Criterion | arena-1 | arena-2 |
|---|---|---|
| 1 Never blocks / no use-after-free | 4 | 3 |
| 2 Trustworthy gaps | 4 | 4 |
| 3 Stalled or dead client | 5 | 3 |
| 4 Testability | 5 | 4 |
| 5 Simplicity | 5 | 3 |

## Defects
**arena-2**
- L4 `PIPE_ACCESS_OUTBOUND`: with no pending read, a dead client is seen only when a write fails. On an idle Premiere it holds the single instance, and the next client gets `busy`.
- L7-9 vs L51: if `CopyToUTF8String` runs before `push()` takes the fence, a late `SetTimeDisplay` calls `strings->` after line 852 has released it. The same applies to `SetEvent(ringEvent)` if `stop()` closes that event (the note does not say it is static).
- L53 "spin until `active` is 0": unbounded, on the Disconnect thread. A producer stuck in a host string call hangs Premiere.
- L21/46: outbox coalescing by key reorders mixer events against edges. It also adds a second bound (256 edges) and more code.

**arena-1**
- L35: "leak the string suite" on timeout is decided in `shutdown()`, not `stop()`. It needs a static `fenceExpired` flag checked before line 852. The note leaves this unstated.
- L8: the `inflight++` / `accepting` pair is Dekker-shaped and needs `seq_cst` on both sides. `signaled` has to be cleared before the drain, not after. Neither point is stated.
- L39: "no string-suite call after release" needs a `released` check added to ProbeHost's `copyString` (line 74). It has none today.

## Merged design
| Choice | Pick |
|---|---|
| Pipe mode | **arena-1**: duplex, overlapped, 1 instance, `FIRST_PIPE_INSTANCE`, `REJECT_REMOTE_CLIENTS`, 64 KB. One read stays pending so a dead idle client frees the pipe. |
| Ring | **arena-1**: static Vyukov MPSC, 1024 x 64 B POD slots, 40 B time field. The wake event is static and never closed. |
| Overflow | Drop-newest, one atomic `dropped` (both notes). |
| Coalescing | **arena-1**: only adjacent `transport.time` in a drained batch, FIFO otherwise. |
| Seq/gap | **arena-1**: `seq += 1 + dropped.exchange(0)`, stamped by the sender and advanced with no client too. A jump means loss and triggers a re-read. `epoch` marks a restart. |
| Teardown fence | **arena-2's order with arena-1's bound.** The whole callback (copy included) sits in `inflight++ / accepting / inflight--`, all `seq_cst`. `stop()`: clear `accepting`, wait at most 1 s for `inflight==0`, set stop and `CancelIoEx`, join the sender, release the host suites. On timeout set `fenceExpired`, and `shutdown()` then skips releasing `strings`. `start()` sets `accepting` only after the sender is running, and gives the connection a new `epoch`. |
| Slow client | **arena-1**: kick when a write has been pending for more than 2 s. |
| No client | **arena-1**: drain, update the transport cache, advance seq. |
| Reconnect | `hello` (epoch, seq, cached state), no replay, re-read through the command pipe. `WaitNamedPipe` every 1 s. |
| Schema | **arena-1**, plus arena-2's `lumetri.changed` name and `lumetri_mode` in hello. Mixer stays out of the cache (arena-2 L28). |
| Tests | arena-1's teardown under 9 firing threads, plus arena-2's callback p99 under 20 us. |

**Verdict:** arena-1, 23 to 17.
