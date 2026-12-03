# Bridge v0.2 wire and registry: architect pass

Goal: background Premiere control, about one tick per action, nothing unproven routed. **M** = measured, **P** = proposed, with the probe that proves it.

## 1. Batch (additive: v0.1 single lines stay valid)

```jsonc
{"id":"r9","verb":"batch","timeout_ms":2000,"args":{"stop_on_error":true,"budget_us":4000,"expect_table":"913f…"},
 "ops":[{"op":"a","verb":"lumetri.get","args":{…}},{"op":"b","verb":"lumetri.set","args":{"parameter":"…","to":0.5}}]}
{"id":"r9","ok":true,"plugin":"0.2.0","result":{"tick":{"seq":81234,"us":158},"ops":[
  {"op":"a","status":"ok","result":{…}},
  {"op":"b","status":"error","error":{"code":"sdk_error","sdk":1348563565}},
  {"op":"c","status":"not_run","reason":"stopped|budget"}]}}
```

- **Running.** Ops run in order in one `Update()`. The batch is **not atomic** (M, probe_c: 3 of 4 faders stayed changed). `stop_on_error` defaults to true.
- **Check first.** Verb, args, lookup, deny and `expect_table` are checked for every op before the first one runs. After that, only `sdk_error` and `budget` can leave a partial state (P: a harness case with a bad id at k shows 0 ran).
- **Budget.** It is checked before each op: 4 ms by default, capped at 8 ms. The first op always runs.
- **Parse refusals (`bad_request`).** A nested batch, more than 64 ops, a read after a write (stale in the same tick; M, "mixer same tick"), or two writes to one target.
- **Read-back.** It goes in the **next request**, and `tick.seq` proves it ran later. Reads before the first write are allowed.
- **`cmd.run` in a batch.** Allowed only when the id's proof has `batched`. Only `addvideotrack` was measured (M, tracks 4 to 6).
- **Idempotency: no dedup op ids.** `ok` means only dispatched, so a dedup table gives false confidence.
  - `set {to}` reads the value inside the op and applies the difference. Sent twice, it is a no-op (P: in B6 the second send gives delta 0).
  - A client may assume: with a reply, each op status is exact. With a code whose "ran" is nothing, nothing ran. With no reply after the write, a prefix ran, each op at most once (CAS). Then read back and resend `to`.
  - The client needs a read deadline of `timeout_ms` + 1 s, which gives `lost`. A Running job blocks `answer()` with no limit.

## 2. Connection: keep one call per connection, one instance

`answer()` blocks per line, so each tick runs at most one job.
- SDK calls stay serial while `Update()` overlap is unproven (probe_d: up to 12 pool threads).
- A batch's leading reads see every earlier write.
- A held connection would starve the other sessions.

PLAN's "open > 1 ms" test cannot fire: 50 singles took 50 ticks, so the open cost hides inside the tick wait (M). Two numbers would change the answer:
- more than 1% of write-then-read pairs need a second tick
- the `busy` rate or wait p95 is above one tick with N sessions

Even then, wait for B5's `maxConcurrentTicks == 1`, then use N instances with a per-tick job cap.

Client fix: `open()` after `WaitNamedPipe` can raise a raw `OSError` (ERROR_PIPE_BUSY). Loop it until the deadline.

## 3. Registry

```python
@dataclass(frozen=True)
class CommandSpec:  # hand-written, cutdeck/native_registry.py; no risk field
    id: CommandId; context: Context; focus: frozenset[Literal["timeline", None]]
    readback: Literal["timeline", "save", "frame", "checkmark", "mixer", "lumetri"]; menu_path: str | None

@dataclass(frozen=True)
class Proof:  # written only by prove-native
    context: Context; id: CommandId; effect: Effect  # SAME_AS_MENU | EFFECT_READ | DID_NOTHING | DIFFERS | INCONCLUSIVE
    undo: Literal["restores", "incomplete", "unmeasured"]; foreground: Literal["kept", "unasserted"]
    batched: bool; table_hash: TableHash; premiere: str; run: str; at: date

@dataclass(frozen=True)
class Route:  # command_for -> Route | None
    spec: CommandSpec; proof: Proof
    def __post_init__(self): assert self.proof.effect in LIVE

def native_undo(receipt: ChangeReceipt) -> dict: ...              # receipt minted by a read-back that changed
def run_unregistered(session: ProofSession, ctx, id) -> dict: ...  # session minted by cdv's scratch checks
```

- **Proofs.** They live in the new `native-proofs.json`, and the ledger's field is dropped. `ledger.py` read-modify-writes the 1.25 MB ledger, so a second writer would be shared mutation. The ledger reads the proofs, and its `prior.get("proof")` carry-over is deleted.
- **Import: 63 Routes.**
  - 60 from `native_replay.json`: 58 SAME-AS-MENU, plus Clear and Cut with UNDO-INCOMPLETE. All `foreground: unasserted`, because no case recorded it (M).
  - The 2 track ids from `native_extra_part1.json`. B1 would otherwise break them.
  - Copy from `20261203-122500-bridge-copy`, the run that told the routes apart.
  - Undo moves behind `native_undo`.
  - `unasserted` proofs route. The "no theft" claim covers only `kept`.
- **Build gate.** The plugin checks `expect_table` in the same tick. Until v0.2, the helper uses doctor's hash.
- **Outside the registry.** `native_command` gives `denied` (class `unregistered`). Only `run_unregistered` runs such an id.
- **Deny: one `cutdeck/deny.json` for all routes.**
  - Each class: `{name, reason, routes, ids, id_prefixes, id_contains, name_suffixes, menu_prefixes}`. No regex.
  - `build.ps1` generates `DenyList.h`.
  - `menu.BLOCKED`, `keys.BLOCKED`, the ledger rules and `neverRun` become loaders.
  - It needs `routes`: menu allows File > Save, keys denies it.
  - Tests: Python and ProbeHost agree over the 1,486-row fixture, and the registry and deny sets do not intersect.
  - Allow data stays in Python, so a new proof needs no reinstall.

## 4. Errors

| code | ran | retry | menu fallback |
|---|---|---|---|
| bad_request, denied, not_found | nothing | no | no |
| build_mismatch, unavailable (pipe absent) | nothing | after reconnect | yes |
| busy | nothing | until deadline | **no**: it takes the foreground |
| expired (was `timeout`), shutting_down | nothing | once | no |
| sdk_error, budget (per op) | earlier ops | budget: the rest | no |
| internal, lost (client) | unknown | no, read back | **no** |

Bug today: `native_bridge.py:54` reports a close before the reply as `unavailable`, which is in `FALLBACK`. The menu can then re-run a command that already ran. The C++ missing-suite `unavailable` becomes `suite_unavailable`.

## PLAN changes

- **B1:** drop `risk`. Route 63 ids, with Undo out. Proof gains `foreground`, `undo` and `batched`. The ledger reads proofs.
- **B2:** `cutdeck/deny.json` with `routes`. The menu route refuses more, so B2 stays review-gated.
- **B5:** table hash plus `expect_table`.
- **B6:** additive batch, check first, no read after a write, `to` setters, the section 2 numbers, and the `lost` and `busy` fixes.
- **B9c:** `cmd.monitor.rulers` and `.guides` are REFUSED-by-rule (preferences). Drop them or ask the operator.
