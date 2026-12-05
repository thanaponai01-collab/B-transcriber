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

function makeInPlaceHost(calls) {
  const sourceSeq = {
    name: "Shoot",
    guid: { toString: () => "seq-1" },
    createCloneAction: () => ({ kind: "clone" }),
  };
  let seqs = [sourceSeq];
  const copySeq = {
    name: "Shoot Copy",
    guid: { toString: () => "seq-2" },
    getProjectItem: async () => ({
      createSetNameAction: (n) => ({ kind: "rename", name: n }),
    }),
  };
  const project = {
    path: "/tmp/proj.prproj",
    getActiveSequence: async () => sourceSeq,
    getSequences: async () => seqs,
    executeTransaction(build) {
      const actions = [];
      build({ addAction: (a) => { actions.push(a); return true; } });
      for (const a of actions) {
        if (a.kind === "clone") { calls.push("clone"); seqs = [sourceSeq, copySeq]; }
        if (a.kind === "rename") { calls.push(["rename", a.name]); copySeq.name = a.name; }
      }
      return true;
    },
    save: async () => { calls.push("save"); return true; },
    close: async () => { calls.push("close"); return true; },
    openSequence: async (s) => { calls.push(["openSequence", s]); return true; },
    setActiveSequence: async (s) => { calls.push(["setActiveSequence", s]); return true; },
  };
  class CloseProjectOptions {
    setPromptIfDirty() { return this; }
    setShowCancelButton() { return this; }
  }
  class OpenProjectOptions {
    setAddToMRUList() { return this; }
    setShowWarningDialog() { return this; }
    setShowConvertProjectDialog() { return this; }
    setShowLocateFileDialog() { return this; }
  }
  const ppro = {
    CloseProjectOptions,
    OpenProjectOptions,
    Project: {
      getActiveProject: async () => project,
      open: async (p) => { calls.push(["open", p]); return project; },
    },
  };
  return { ppro, project, copySeq };
}

test("roughCut.follow: compiledCut duplicates, saves, stages, closes, commits, reopens and opens the sequence", async () => {
  const ctl = createController({ render: () => {} });
  const job = { job_id: "job-9", state: "ready", output: "native", cuts: { cuts_frames: [[1, 2]], ticks_per_frame: "1" },
    context: { sequence_id: "seq-1", sequence_name: "Shoot" }, result_name: "Shoot_Cut" };
  const storage = createMockStorage({ [KEY]: JSON.stringify(job) });
  const calls = [];
  const { ppro, copySeq } = makeInPlaceHost(calls);
  const rpc = async (req) => {
    calls.push(["rpc", req.type]);
    if (req.type === "slice_cuts") {
      assert.equal(req.in_place, true);
      assert.equal(req.stage_only, true);
      assert.equal(req.sequence_id, "seq-2");
      return { staged_path: "/tmp/.proj.prproj.tmp", sequence_id: "seq-2", name: "Shoot_Cut", cuts: 1, removed_ticks: "254016000000", splits: 0 };
    }
    if (req.type === "commit_prproj") {
      assert.equal(req.staged_path, "/tmp/.proj.prproj.tmp");
      return { committed: true };
    }
    return {};
  };
  const roughCut = createRoughCutFeature({ ppro, ctl, rpc, storage });
  await roughCut.follow({ ...job });
  assert.deepEqual(calls, [
    "clone",
    ["rename", "Shoot_Cut"],
    "save",
    ["rpc", "slice_cuts"],
    "close",
    ["rpc", "commit_prproj"],
    ["open", "/tmp/proj.prproj"],
    ["openSequence", copySeq],
    ["setActiveSequence", copySeq],
  ]);
  assert.equal(storage.getItem(KEY), null);
  assert.equal(ctl.state.status.level, "ready");
});

test("roughCut.follow: compiledCut still reopens the project if commit_prproj fails", async () => {
  const ctl = createController({ render: () => {} });
  const job = { job_id: "job-10", state: "ready", output: "native", cuts: { cuts_frames: [[1, 2]], ticks_per_frame: "1" },
    context: { sequence_id: "seq-1", sequence_name: "Shoot" }, result_name: "Shoot_Cut" };
  const storage = createMockStorage({ [KEY]: JSON.stringify(job) });
  const calls = [];
  const { ppro } = makeInPlaceHost(calls);
  const rpc = async (req) => {
    calls.push(["rpc", req.type]);
    if (req.type === "slice_cuts") {
      return { staged_path: "/tmp/.proj.prproj.tmp", sequence_id: "seq-2", name: "Shoot_Cut", cuts: 1, removed_ticks: "0", splits: 0 };
    }
    throw new Error("commit boom");
  };
  const roughCut = createRoughCutFeature({ ppro, ctl, rpc, storage });
  await assert.rejects(roughCut.follow({ ...job }), /commit boom/);
  assert.ok(calls.some((c) => Array.isArray(c) && c[0] === "open" && c[1] === "/tmp/proj.prproj"));
});
