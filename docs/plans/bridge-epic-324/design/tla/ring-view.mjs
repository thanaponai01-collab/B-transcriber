const shut = (v) => (v.freed ? "freed" : v.dropped ? "shutting down" : "live");
const client = (v) => (v.connected ? "client connected" : "no client");
export const state = (v) => [shut(v), `${client(v)}, sender ${v.spc}`];
export const group = (v) => (v.touchedFreed ? "bug" : v.dropped ? "closing" : "live");
export const colors = { live: "blue", closing: "yellow", bug: "orange" };
export const title = "CutDeck Bridge event stream";
const words = {
  CallbackFires: "a callback fires",
  CallbackTakesSeq: "the callback takes a seq",
  CallbackAppends: "the callback appends to the ring",
  SenderTakesClient: "the sender picks up the connection",
  SenderCopies: "the sender copies what the client is owed",
  SenderWrites: "the client reads one message",
  SenderAborts: "the write fails",
  SenderExits: "the sender thread exits",
  ClientConnects: "the client connects and asks to resume",
  ClientDisconnects: "the client disconnects",
  ShutdownBegins: "Premiere calls Disconnect",
  ShutdownJoinsSender: "Disconnect joins the sender",
  RingFreed: "the ring is freed",
  Settled: null,
};
export const step = (action) => (action in words ? words[action] : action);
