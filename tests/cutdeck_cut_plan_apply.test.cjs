const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");

const {
  cutsToTicks, planCutApply, verifyReadBack,
} = require("../uxp/cutdeck/timeline/cutPlanApply.js");

const golden = JSON.parse(fs.readFileSync(path.join(__dirname, "fixtures", "cutdeck_native_plan_golden.json"), "utf8"));
const TPF = BigInt(golden.ticks_per_frame);
const F = (n) => BigInt(n) * TPF;

function item(mediaType, track, start, end, mediaIn, extra = {}) {
  return { id: `${mediaType}${track}@${start}`, name: `${mediaType}${track}`, mediaType, track,
    startTicks: F(start), endTicks: F(end), inTicks: F(mediaIn), speed: 1, ...extra };
}

function toFrames(items, plan) {
  const out = [];
  items.forEach((it, i) => {
    for (const p of plan.edits[i].pieces) {
      out.push([it.mediaType, it.track, Number(p.startTicks / TPF), Number(p.endTicks / TPF), Number(p.inTicks / TPF)]);
    }
  });
  return out.sort((a, b) => (JSON.stringify(a) < JSON.stringify(b) ? -1 : 1));
}

test("golden: planner matches xml_recut.recut() frame-for-frame on the captured synced stack", () => {
  const items = golden.before.map(([k, t, s, e, i]) => item(k, t, s, e, i));
  const plan = planCutApply(items, cutsToTicks(golden, golden.ticks_per_frame));
  assert.equal(plan.refusal, undefined);
  const sortKey = (r) => JSON.stringify(r);
  assert.deepEqual(toFrames(items, plan).map(sortKey).sort(), golden.after.map(sortKey).sort());
});

test("read-back: an item left behind inside a cut is reported, not ignored", () => {
  const items = [item("video", 0, 0, 100, 0)];
  const plan = planCutApply(items, [[F(40), F(60)]]);
  const actual = plan.edits[0].pieces.map((p) => ({ ...items[0], ...p }));
  actual.push({ ...items[0], startTicks: F(80), endTicks: F(100), inTicks: F(80) });
  assert.deepEqual(verifyReadBack(items, plan, actual).length, 1);
});

test("head trim: a clip starting inside a cut keeps media continuity", () => {
  const { edits } = planCutApply([item("video", 1, 27, 200, 0)], [[F(10), F(40)]]);
  assert.equal(edits[0].op, "trim");
  assert.deepEqual(edits[0].pieces, [{ startTicks: F(10), endTicks: F(170), inTicks: F(13) }]);
});

test("refusal: whole plan, names clip and timecode, only when a cut lands inside", () => {
  const cuts = [[F(50), F(60)]];
  const fast = item("video", 0, 40, 80, 0, { speed: 2, name: "B-roll" });
  assert.match(planCutApply([item("video", 1, 0, 100, 0), fast], cuts).refusal,
    /B-roll \(video track 1\) at 00:00:01\.333-00:00:02\.666 is at 200% speed/);
  for (const flag of [{ reversed: true }, { isTransition: true }, { isNested: true }, { isMulticam: true }]) {
    assert.ok(planCutApply([item("video", 0, 40, 80, 0, flag)], cuts).refusal, JSON.stringify(flag));
  }
  // The same clip wholly after the cut only moves — allowed.
  const moved = planCutApply([item("video", 0, 70, 90, 0, { speed: 2, isNested: true })], cuts);
  assert.equal(moved.refusal, undefined);
  assert.equal(moved.edits[0].op, "move");
});

test("cutsToTicks: refuses a frame-grid mismatch and malformed lists", () => {
  assert.throws(() => cutsToTicks({ ticks_per_frame: "8475667200", cuts_frames: [[1, 2]] }, "10584000000"), /ticks\/frame/);
  assert.throws(() => cutsToTicks({ ticks_per_frame: String(TPF), cuts_frames: [[5, 5]] }, TPF), /empty/);
  assert.throws(() => cutsToTicks({ ticks_per_frame: String(TPF), cuts_frames: [[5, 9], [8, 12]] }, TPF), /overlaps/);
  assert.deepEqual(cutsToTicks({ ticks_per_frame: String(TPF), cuts_frames: [[1, 2]] }, String(TPF)), [[F(1), F(2)]]);
});
