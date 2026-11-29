const test = require("node:test");
const assert = require("node:assert/strict");
const path = require("node:path");
const fs = require("node:fs");

const { normalizeSelection, ticks, serialize, OUT_CONVENTION, OUT_CONVENTIONS } = require("../uxp/cutdeck/timelineRange.js");
const { probeMarksAndTiming, formatReport, identifyRate } = require("../uxp/cutdeck/capabilityProbe.js");

// Standard broadcast ticks-per-frame constants
const TPS = 254016000000n;
const TPF_2997 = 8475667200n;

// --- Phase 3: Adversarial Attack Suite for Issue #57 Correctness Gate ---

// 1. Dead Code Isolation Invariants
for (const [file, message] of [["assemblyPlan.js", "must be completely removed from filesystem"],
  ["assembleProbe.js", "must not exist in uxp/cutdeck"]]) {
  test(`ATTACK [dead-code]: ${file} is physically unresolvable and cannot be required`, () => {
    assert.throws(() => require(`../uxp/cutdeck/${file}`), (err) => err.code === "MODULE_NOT_FOUND",
      `${file} ${message}`);
  });
}

test("ATTACK [dead-code]: no production file or test imports assemblyPlan or planAppend", () => {
  const root = path.join(__dirname, "..");
  const scanDirs = [path.join(root, "uxp"), path.join(root, "tests")];

  function scan(dir) {
    const results = [];
    for (const ent of fs.readdirSync(dir, { withFileTypes: true })) {
      if (ent.name === "node_modules" || ent.name === "package") continue;
      const full = path.join(dir, ent.name);
      if (ent.isDirectory()) results.push(...scan(full));
      else if (ent.name.endsWith(".js") || ent.name.endsWith(".cjs") || ent.name.endsWith(".html")) {
        const content = fs.readFileSync(full, "utf8");
        // Exclude this gate test itself from self-matching literal strings
        if (ent.name === "cutdeck_gate_issue57.test.cjs") continue;
        if (/assemblyPlan|planAppend/i.test(content)) {
          results.push(`${path.relative(root, full)}: matched assemblyPlan/planAppend`);
        }
      }
    }
    return results;
  }

  const matches = scanDirs.flatMap(scan);
  assert.deepEqual(matches, [], `Forbidden dead references found: ${matches.join(", ")}`);
});

// 2. Hostile & Edge Timing Attacks on normalizeSelection & ticks
test("ATTACK [timing-edge]: unverified convention rejects regardless of casing, type or whitespace", () => {
  const base = { inTicks: "0", outTicks: TPF_2997.toString(), ticksPerFrame: TPF_2997.toString() };
  for (const badConv of [null, undefined, "", "EXCLUSIVE", "exclusive ", " inclusive", "true", 1, {}, []]) {
    assert.throws(
      () => normalizeSelection({ ...base, outConvention: badConv }),
      /convention has not been verified/,
      `Convention ${JSON.stringify(badConv)} must be rejected`
    );
  }
});

test("ATTACK [timing-edge]: negative In point is strictly refused", () => {
  const base = { outTicks: (10n * TPF_2997).toString(), ticksPerFrame: TPF_2997.toString(), outConvention: "exclusive" };

  assert.throws(() => normalizeSelection({ ...base, inTicks: "-1" }), /before the start of the sequence/);
  assert.throws(() => normalizeSelection({ ...base, inTicks: -8475667200n }), /before the start of the sequence/);
});

test("ATTACK [timing-edge]: out of bounds against sequence end is caught", () => {
  const base = {
    inTicks: "0",
    outTicks: (100n * TPF_2997).toString(),
    endTicks: (99n * TPF_2997).toString(),
    ticksPerFrame: TPF_2997.toString(),
    outConvention: "exclusive",
  };

  assert.throws(() => normalizeSelection(base), /past the end of the sequence/);

  // Exactly at sequence end is valid
  const exact = normalizeSelection({ ...base, endTicks: (100n * TPF_2997).toString() });
  assert.equal(exact.frames, 100n);
});

test("ATTACK [timing-edge]: off-grid marks reject without silent rounding", () => {
  const base = { ticksPerFrame: TPF_2997.toString(), outConvention: "exclusive" };

  // 1 tick off-grid on inTicks
  assert.throws(
    () => normalizeSelection({ ...base, inTicks: "1", outTicks: (10n * TPF_2997).toString() }),
    /not a whole number of frames/
  );

  // 1 tick off-grid on outTicks
  assert.throws(
    () => normalizeSelection({ ...base, inTicks: "0", outTicks: (10n * TPF_2997 + 1n).toString() }),
    /not a whole number of frames/
  );
});

// 3. Adversarial Host Mocks against Capability Probe Marks & Timing
test("ATTACK [probe]: probe survives crashing sequence getters and reports clean findings", async () => {
  const hostileHost = {
    Project: {
      getActiveProject: async () => ({
        getActiveSequence: async () => ({
          name: "HostileSeq",
          getTimebase: async () => { throw new Error("Timebase API corrupt"); },
          getInPoint: async () => { throw new Error("InPoint crashed"); },
          getOutPoint: async () => null,
          getEndTime: async () => ({ ticks: "0", seconds: 0 }),
        }),
      }),
    },
  };

  const report = await probeMarksAndTiming(hostileHost);
  assert.equal(report.complete, true);
  assert.equal(report.verdict, null);
  const timebaseFinding = report.findings.find((f) => f.id === "timebase");
  assert.match(timebaseFinding.evidence.error, /Timebase API corrupt/);
  assert.equal(timebaseFinding.answer, "call failed");

  const formatted = formatReport(report);
  assert.match(formatted, /Phase 0 probe 1/);
  assert.doesNotMatch(formatted, /undefined|\[object Object\]/);
});
