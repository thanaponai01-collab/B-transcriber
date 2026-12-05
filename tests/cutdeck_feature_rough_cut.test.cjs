const test = require("node:test");
const assert = require("node:assert/strict");
const { createRoughCutFeature, KEY } = require("../uxp/cutdeck/features/roughCut.js");
const { createController } = require("../uxp/cutdeck/features/controller.js");

function createMockStorage(initial = {}) {
  const store = new Map(Object.entries(initial));
  return {
    getItem: (k) => (store.has(k) ? store.get(k) : null),
    setItem: (k, v) => store.set(k, String(v)),
    removeItem: (k) => store.delete(k),
  };
}

test("a running job is followed by pushed events, not status polling", async () => {
  const ctl = createController({ render: () => {} });
  const storage = createMockStorage({ [KEY]: JSON.stringify({ job_id: "job-5", state: "running" }) });
  const calls = [];
  const rpc = async (req) => { calls.push(req.type); return req.type === "status" ? { job_id: "job-5", state: "running", progress: { pct: 5, stage: "Detecting speech" } } : {}; };
  const seen = [];
  rpc.watch = async (jobId, onUpdate) => {
    calls.push("watch");
    onUpdate({ job_id: jobId, state: "running", progress: { pct: 50, stage: "Transcribing speech" } });
    seen.push(ctl.state.status.text);
    return { job_id: jobId, state: "no_cuts" };
  };
  const roughCut = createRoughCutFeature({ ppro: {}, ctl, rpc, storage, progressText: (job) => job.progress.stage });
  await roughCut.onResumeJob();
  assert.deepEqual(calls, ["hello", "status", "watch"]);
  assert.deepEqual(seen, ["Transcribing speech"]);
  assert.match(ctl.state.status.text, /No cuts found/);
});

test("a job the helper lost in a restart is cleared with its message", async () => {
  const ctl = createController({ render: () => {} });
  const storage = createMockStorage({ [KEY]: JSON.stringify({ job_id: "job-6", state: "running" }) });
  const rpc = async (req) => (req.type === "status"
    ? { job_id: "job-6", state: "interrupted", message: "The CutDeck helper restarted while this job ran; start it again" } : {});
  const roughCut = createRoughCutFeature({ ppro: {}, ctl, rpc, storage });
  await roughCut.onResumeJob();
  assert.equal(storage.getItem(KEY), null);
  assert.equal(ctl.state.status.level, "error");
  assert.match(ctl.state.status.text, /restarted while this job ran/);
});

test("roughCut.follow: a cut that failed after its copy was made clears the job, so Resume cannot make a second copy", async () => {
  const ctl = createController({ render: () => {} });
  const job = { job_id: "job-7", state: "ready", output: "native", cuts: { cuts_frames: [[1, 2]], ticks_per_frame: "1" },
    context: { sequence_id: "seq-1", sequence_name: "Shoot" }, result_name: "Shoot_Cut" };
  const storage = createMockStorage({ [KEY]: JSON.stringify(job) });
  const seq = { guid: { toString: () => "seq-1" } };
  const ppro = { Project: { getActiveProject: async () => ({ getActiveSequence: async () => seq }) } };
  const applyCut = async () => { throw Object.assign(new Error("boom"), { copyCreated: true }); };
  const roughCut = createRoughCutFeature({ ppro, ctl, rpc: async () => {}, storage, applyCut });
  await assert.rejects(roughCut.follow({ ...job }), /boom/);
  assert.equal(storage.getItem(KEY), null);
});

test("roughCut.follow: a cut that failed before any copy stays resumable", async () => {
  const ctl = createController({ render: () => {} });
  const job = { job_id: "job-8", state: "ready", output: "native", cuts: { cuts_frames: [[1, 2]], ticks_per_frame: "1" },
    context: { sequence_id: "seq-1", sequence_name: "Shoot" }, result_name: "Shoot_Cut" };
  const storage = createMockStorage({ [KEY]: JSON.stringify(job) });
  const seq = { guid: { toString: () => "seq-1" } };
  const ppro = { Project: { getActiveProject: async () => ({ getActiveSequence: async () => seq }) } };
  const applyCut = async () => { throw new Error("Cannot cut natively: nested"); };
  const roughCut = createRoughCutFeature({ ppro, ctl, rpc: async () => {}, storage, applyCut });
  await assert.rejects(roughCut.follow({ ...job }), /Cannot cut natively/);
  assert.notEqual(storage.getItem(KEY), null);
});

test("roughCut.follow: compiledCut imports the sliced sequence and opens it via project.openSequence", async () => {
  const ctl = createController({ render: () => {} });
  const job = { job_id: "job-9", state: "ready", output: "native", cuts: { cuts_frames: [[1, 2]], ticks_per_frame: "1" },
    context: { sequence_id: "seq-1", sequence_name: "Shoot" }, result_name: "Shoot_Cut" };
  const storage = createMockStorage({ [KEY]: JSON.stringify(job) });
  const sourceSeq = { name: "Shoot", guid: { toString: () => "seq-1" } };
  const importedSeq = { name: "Shoot_Cut", guid: { toString: () => "seq-2" } };
  const calls = [];
  const project = {
    path: "/tmp/proj.prproj",
    getActiveSequence: async () => sourceSeq,
    save: async () => { calls.push("save"); return true; },
    importSequences: async (donorPath, guids) => { calls.push(["importSequences", donorPath, guids]); return true; },
    getSequences: async () => [sourceSeq, importedSeq],
    openSequence: async (s) => { calls.push(["openSequence", s]); return true; },
    setActiveSequence: async (s) => { calls.push(["setActiveSequence", s]); return true; },
  };
  const ppro = {
    Project: { getActiveProject: async () => project },
    Guid: { fromString: (s) => ({ raw: s }) },
  };
  const rpc = async (req) => {
    calls.push(["rpc", req.type]);
    return { donor_path: "/tmp/donor.prproj", sequence_id: "seq-2", name: "Shoot_Cut", cuts: 1, removed_ticks: "254016000000", splits: 0 };
  };
  const roughCut = createRoughCutFeature({ ppro, ctl, rpc, storage });
  await roughCut.follow({ ...job });
  assert.deepEqual(calls, [
    "save",
    ["rpc", "slice_cuts"],
    ["importSequences", "/tmp/donor.prproj", [{ raw: "seq-2" }]],
    ["openSequence", importedSeq],
    ["setActiveSequence", importedSeq],
  ]);
  assert.equal(storage.getItem(KEY), null);
  assert.equal(ctl.state.status.level, "ready");
});
