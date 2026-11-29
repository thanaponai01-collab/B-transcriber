const test = require("node:test");
const assert = require("node:assert/strict");
const { ensureHelperRunning, deriveHelperScriptPath } = require("../uxp/cutdeck/helperStart.js");

const FAKE_SCRIPT_PATH = "D:\\repo\\Start CutDeck.cmd";

function fakeClock() {
  let t = 0;
  return {
    now: () => t,
    sleep: async (ms) => { t += ms; },
  };
}

test("helper already running: no shell launch, no prompt", async () => {
  const rpc = async () => ({ version: "cutdeck-xml-1" });
  let openPathCalls = 0;
  const shell = { openPath: async () => { openPathCalls++; return ""; } };

  const result = await ensureHelperRunning({ rpc, shell, version: "cutdeck-xml-1" });

  assert.deepEqual(result, { started: false, alreadyRunning: true });
  assert.equal(openPathCalls, 0);
});

test("helper starts within the poll window", async () => {
  let pingCount = 0;
  const rpc = async () => {
    pingCount++;
    if (pingCount <= 3) throw new Error("Cannot reach CutDeck helper.");
    return { version: "cutdeck-xml-1" };
  };
  let openPathCalls = 0;
  const shell = { openPath: async () => { openPathCalls++; return ""; } };
  const { now, sleep } = fakeClock();

  const result = await ensureHelperRunning({
    rpc, shell, now, sleep, version: "cutdeck-xml-1", scriptPath: FAKE_SCRIPT_PATH,
  });

  assert.deepEqual(result, { started: true, alreadyRunning: false });
  assert.equal(openPathCalls, 1);
});

test("a shell without openPath fails clearly instead of crashing", async () => {
  const rpc = async () => { throw new Error("Cannot reach CutDeck helper."); };

  await assert.rejects(
    ensureHelperRunning({ rpc, shell: {}, version: "cutdeck-xml-1" }),
    /Start CutDeck\.cmd/
  );
});

test("ensureHelperRunning throws when opts.version is missing", async () => {
  await assert.rejects(
    ensureHelperRunning({ rpc: async () => {} }),
    /opts\.version is required/
  );
});

test("deriveHelperScriptPath finds the repo root from the plugin's own folder (Windows)", () => {
  const script = deriveHelperScriptPath("D:\\repo\\uxp\\cutdeck");
  assert.equal(script, "D:\\repo\\Start CutDeck (Hidden).vbs");
});

// restartHelper: every panel start asks a running helper to replace itself (fresh code).
const { restartHelper } = require("../uxp/cutdeck/helperStart.js");

test("restartHelper does nothing when no helper is running", async () => {
  const calls = [];
  const rpc = async (req) => { calls.push(req.type); throw new Error("Cannot reach CutDeck helper."); };
  assert.equal(await restartHelper({ rpc, version: "v", ...fakeClock() }), "not-running");
  assert.deepEqual(calls, ["hello"], "never asks to restart, never launches");
});

test("restartHelper keeps a busy (or too old) helper", async () => {
  const rpc = async (req) => {
    if (req.type === "restart") throw new Error("CutDeck is processing a job; it restarts once that finishes");
    return { version: "v", pid: 1 };
  };
  assert.match(await restartHelper({ rpc, version: "v", ...fakeClock() }), /^kept: CutDeck is processing a job/);
});

test("restartHelper says so when no helper comes back", async () => {
  const rpc = async (req) => {
    if (req.type === "restart") return { restarting: true };
    if (rpc.asked) throw new Error("Cannot reach CutDeck helper.");
    rpc.asked = true;
    return { version: "v", pid: 1 };
  };
  await assert.rejects(restartHelper({ rpc, version: "v", ...fakeClock() }), /did not come back/);
});

// A helper left running from before a VERSION bump holds the port but refuses `hello`. Launching
// a second one is doomed (the port is taken), so both entry points must restart it in place.
function staleHelper() {
  const calls = [];
  let version = "cutdeck-xml-2";
  let pid = 100;
  const rpc = async (req) => {
    calls.push(req.type);
    if (req.type === "restart") { version = null; return { restarting: true }; }
    if (version === null) { version = "cutdeck-xml-3"; pid = 200; throw new Error("Cannot reach CutDeck helper."); }
    if (req.version !== version) {
      throw Object.assign(new Error("Panel/helper version mismatch"), { code: "version_mismatch" });
    }
    return { version, pid };
  };
  return { rpc, calls };
}

test("the start timeout points at helper.log, where a hidden helper records why it failed", async () => {
  const rpc = async () => { throw new Error("Cannot reach CutDeck helper."); };
  await assert.rejects(
    ensureHelperRunning({ rpc, shell: { openPath: async () => "" }, version: "v",
      scriptPath: FAKE_SCRIPT_PATH, timeoutMs: 1000, ...fakeClock() }),
    /output[\\/]premiere[\\/]helper\.log/
  );
});

test("restartHelper restarts a helper still running an older version", async () => {
  const { rpc, calls } = staleHelper();
  assert.equal(await restartHelper({ rpc, version: "cutdeck-xml-3", ...fakeClock() }), "restarted");
  assert.deepEqual(calls.slice(0, 2), ["hello", "restart"]);
});

test("ensureHelperRunning restarts a stale-version helper instead of launching a doomed second one", async () => {
  const { rpc, calls } = staleHelper();
  let openPathCalls = 0;
  const shell = { openPath: async () => { openPathCalls++; return ""; } };
  const clock = fakeClock();
  const result = await ensureHelperRunning({
    rpc, shell, version: "cutdeck-xml-3", scriptPath: FAKE_SCRIPT_PATH, ...clock,
  });
  assert.deepEqual(result, { started: true, alreadyRunning: false });
  assert.equal(openPathCalls, 0);
  assert.ok(clock.now() < 2000, `came up in ${clock.now()} ms, not after the 15 s launch timeout`);
  assert.ok(calls.includes("restart"));
});
