const ticks = (v) => Object.values(v.tick);
const phase = (v) => {
  if (v.shutDone) return "Premiere shut the plugin down";
  if (v.cur === 0) return "starting";
  const at = (f) => Object.values(f)[v.cur - 1];
  const d = at(v.dpc);
  return `bridge ${v.cur}: ${d === "none" ? at(v.life) : `Disconnect ${d}`}`;
};
const detail = (v) => {
  const f = [];
  const inHost = ticks(v).filter((p) => p === "inVerb").length;
  if (inHost) f.push(`${inHost} verb(s) in the host`);
  if (Object.values(v.hung).includes(true)) f.push("a verb is stuck");
  if (v.fenceExpired) f.push("fence timed out");
  if (Object.values(v.hostGone).includes(true)) f.push("a host released");
  if (v.stringsGone) f.push("strings released");
  if (Object.values(v.freed).includes(true)) f.push("a bridge freed");
  return f.length ? f.join(", ") : "quiet";
};
export const state = (v) => [phase(v), detail(v)];
const broken = (v) =>
  v.touchedFreed || v.stringAfterRelease || v.emptyTickLocked || ticks(v).filter((p) => p === "inVerb").length > 1;
export const group = (v) => (broken(v) ? "bug" : v.shutDone ? "closing" : "live");
export const colors = { live: "blue", closing: "yellow", bug: "orange" };
export const title = "CutDeck Bridge as built (PR #332): lifetime";
const words = {
  NextConnect: "Premiere calls Connect",
  StartSpawns: "start() spawns the pipe thread",
  StartFails: "start() fails",
  Publish: "Connect publishes the bridge in live",
  ClearSlot: "Disconnect clears live",
  Halt: "stop() sets stopping",
  JoinPipe: "stop() joins the pipe thread",
  ClearQueue: "stop() clears the queue",
  FenceDone: "no tick is counted: stop() releases the host",
  FenceTimesOut: "the 1 s tick fence times out",
  Shutdown: "Premiere calls Shutdown",
  PipeTop: "the pipe thread checks stopping and reads",
  ReadStopped: "the read ends on the stop event",
  ClientBytes: "the client sends bytes with no newline",
  ClientLine: "the client sends a request line",
  Answer: "the pipe thread queues the request",
  WaitEnds: "the pipe thread's wait ends",
  Reply: "the pipe thread writes the reply",
  UpdateEnters: "Premiere calls Update (live.load)",
  Count: "Update counts itself in",
  EarlyRead: "Update reads stopping and queued",
  LateCount: "Update counts itself in",
  ReadStopping: "Update reads stopping",
  ReadQueued: "Update reads queued",
  Flag: "Update sets verbInHost",
  Swap: "Update takes the queue",
  Unflag: "Update clears queued",
  Loop: "Update claims the next job",
  VerbReturns: "the verb returns",
  VerbHangs: "the verb never returns",
  Mark: "Update marks the job done",
  Lower: "Update lowers verbInHost",
  Leave: "Update counts itself out",
  Settled: null,
};
export const step = (action) => (action in words ? words[action] : action);
