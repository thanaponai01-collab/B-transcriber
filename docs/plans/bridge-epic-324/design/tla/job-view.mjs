const ticks = (v) => Object.values(v.tick);
const inVerb = (v) => ticks(v).some((t) => t === "inVerb");
const bridge = (v) =>
  v.shut === "gone" ? "freed" : v.shut === "returned" ? "Disconnect past join" : v.shut === "joining" ? "Disconnect waiting for pipe thread" : "live";
const pipe = {
  idle: "no request",
  waiting: "pipe waits (deadline)",
  waitingNoDeadline: "pipe waits (no deadline)",
  replied: "answered",
  exited: "pipe thread gone",
};
const verb = { idle: "", running: ", verb running", hung: ", verb hung", returned: "" };
const inFlight = (v) => ticks(v).some((t) => ["entered", "marking", "notifying"].includes(t));
const answered = (v) => (v.answer === "none" ? "" : ` (${v.answer.replace("_", " ")})`);
export const state = (v) => [
  bridge(v),
  `${pipe[v.pipe]}${v.pipe === "replied" || v.pipe === "exited" ? answered(v) : ""}${verb[v.verb]}` +
    (v.touchedFreed ? ", Update used the freed bridge" : inFlight(v) ? ", Update in flight" : ""),
];
export const group = (v) => (v.touchedFreed ? "bug" : v.shut === "live" ? "live" : "closing");
export const colors = { live: "blue", closing: "yellow", bug: "orange" };
export const title = "CutDeck Bridge command job";
const words = {
  UpdateEnters: "an Update() call starts",
  TakeQueue: "Update takes the queue",
  Claim: "Update claims the job",
  VerbReturns: "the verb returns",
  VerbHangs: "the verb blocks forever",
  MarkDone: "Update marks the job done",
  Notify: "Update wakes the pipe thread",
  Request: "a request arrives",
  WaitEnds: "the deadline passes or the job is done",
  NoDeadlineWaitEnds: "the job is done",
  PipeExits: "the pipe thread exits",
  DisconnectBegins: "Premiere calls Disconnect",
  JoinReturns: "Disconnect joins the pipe thread",
  Free: "the bridge is freed",
  Settled: null,
};
const waitEnds = {
  result: "the job is done",
  timeout: "the deadline passes",
  shutting_down: "Disconnect wakes the pipe thread",
  still_running: "the deadline passes while the verb runs",
};
export const step = (action, from, to) =>
  action === "WaitEnds"
    ? to.pipe === "waitingNoDeadline" ? waitEnds.still_running : waitEnds[to.answer]
    : action in words ? words[action] : action;
