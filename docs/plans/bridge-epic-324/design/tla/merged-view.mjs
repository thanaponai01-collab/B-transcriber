const phase = (v) => {
  if (v.shutDone) return "Premiere shut the plugin down";
  if (v.life === "failed") return "Connect failed";
  if (v.life !== "live") return "starting";
  return {
    none: "live",
    fencing: "Disconnect waits for callbacks",
    halting: "Disconnect stops the threads",
    joinSender: "Disconnect stops the threads",
    joinPipe: "Disconnect stops the threads",
    tickFence: "Disconnect waits for Update calls",
    releasing: "Disconnect releases the host",
    clearing: "Disconnect releases the host",
    returned: "Disconnect returned",
  }[v.dpc];
};
const cbs = (v) => Object.values(v.wpc);
const detail = (v) => {
  const f = [];
  if (cbs(v).includes("hung")) f.push("a callback is stuck in the host");
  else if (cbs(v).some((p) => ["copying", "precopy"].includes(p))) f.push("a callback is about to copy a string");
  if (v.verb === "running") f.push("a command is running");
  if (v.verb === "hung") f.push("a command is stuck in the host");
  if (v.pipe === "waitingNoDeadline") f.push("the pipe thread waits with no deadline");
  if (v.connected) f.push("event client connected");
  if (v.fenceExpired) f.push("fence timed out");
  if (v.hostGone) f.push("host released");
  if (v.stringsGone) f.push("strings released");
  if (v.freed) f.push("bridge freed");
  return f.length ? f.join(", ") : "quiet";
};
export const state = (v) => [phase(v), detail(v)];
const broken = (v) =>
  v.touchedFreed || v.stringAfterRelease || v.earlyGap || (v.hostGone && ["running", "hung"].includes(v.verb));
export const group = (v) => (broken(v) ? "bug" : v.dpc === "none" && !v.shutDone ? "live" : "closing");
export const colors = { live: "blue", closing: "yellow", bug: "orange" };
export const title = "CutDeck Bridge v0.2: events and lifetime";
const words = {
  StartFails: "Connect fails",
  StartSpawns: "the sender and pipe threads start",
  StartAccepts: "callbacks are accepted",
  Fire: "a callback fires",
  PreCopy: "the callback copies its string",
  PreCount: "the callback counts itself in",
  CheckAccepting: "the callback checks it is accepted",
  Copy: "the callback copies its string",
  CopyHangs: "the host string call never returns",
  Claim: "the callback claims a slot or drops the event",
  Publish: "the callback publishes its slot",
  Drain: "the sender stamps the next event",
  FoldTake: "the sender takes the drop count",
  FoldCheck: "the sender reports the drops",
  Greet: "the client gets hello",
  WriteDone: "the client reads one message",
  Kick: "a stalled client is kicked",
  Relisten: "the sender listens again",
  SenderExits: "the sender thread exits",
  ClientConnects: "an event client connects",
  ClientDies: "the event client goes away",
  UpdateEnters: "Premiere calls Update",
  TakeQueue: "Update takes the queue",
  ClaimJob: "Update starts the command",
  VerbReturns: "the command returns",
  VerbHangs: "the command never returns",
  MarkDone: "Update marks the command done",
  Notify: "Update wakes the pipe thread",
  Request: "a command request arrives",
  WaitEnds: "the pipe thread's wait ends",
  NoDeadlineWaitEnds: "the command is done",
  PipeExits: "the pipe thread exits",
  StopBegins: "Premiere calls Disconnect",
  FenceDone: "no callback is inside",
  FenceTimesOut: "the 1 s callback fence times out",
  Halt: "Disconnect sets stop and cancels I/O",
  JoinSender: "Disconnect joins the sender",
  JoinPipe: "Disconnect joins the pipe thread",
  TickFenceDone: "no Update call is inside",
  TickFenceTimesOut: "the Update fence times out",
  Release: "Disconnect releases the host suites",
  ClearSlot: "Disconnect clears the slot and returns",
  LastHolderFrees: "the last holder frees the bridge",
  Shutdown: "Premiere calls Shutdown",
  Settled: null,
};
export const step = (action, from, to) =>
  action === "WaitEnds" && to.pipe === "waitingNoDeadline"
    ? "the deadline passes while the command runs"
    : action in words ? words[action] : action;
