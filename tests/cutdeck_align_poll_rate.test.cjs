/* The Transform tab's heartbeat poll: fast (150 ms) for 2 s after activity, then once a second,
   backing off to once every 4 s while nothing changes. The timer ticks every 150 ms either way,
   so the idle rate has to be enforced per tick. */
const test = require("node:test");
const assert = require("node:assert/strict");
const { createAlignFeature } = require("../uxp/cutdeck/features/align.js");
const { createController } = require("../uxp/cutdeck/features/controller.js");

test("align poll: a change or activity brings the idle rate back to once a second", async (t) => {
  t.mock.timers.enable({ apis: ["setInterval", "Date"], now: 1_000_000 });
  let name = "A";
  const seq = { get name() { return name; } };
  const ppro = { Project: { getActiveProject: () => ({ getActiveSequence: () => seq }) } };
  const ctl = createController({ render: () => {}, initialState: { sequence: null, transform: null } });
  const align = createAlignFeature({ ppro, ctl });
  const run = async (ms) => {
    for (let i = 0; i < ms / 150; i++) {
      t.mock.timers.tick(150);
      await new Promise((resolve) => setImmediate(resolve));
    }
  };
  align.startPolling();
  await run(12000);
  assert.equal(align.currentPollInterval(), 4000);
  name = "B";
  let reset = false;
  for (let ms = 0; ms < 4500 && !reset; ms += 150) {
    await run(150);
    reset = align.currentPollInterval() === 1000;
  }
  assert.ok(reset, "a changed read did not reset the idle rate");
  await run(6000);
  assert.ok(align.currentPollInterval() > 1000);
  align.noteActivity();
  t.mock.timers.tick(2500);
  assert.equal(align.currentPollInterval(), 1000, "activity did not reset the idle rate");
  align.stopPolling();
});

test("align poll: the pointer entering the panel does not read fully while the playhead moves", async (t) => {
  t.mock.timers.enable({ apis: ["setInterval", "Date"], now: 1_000_000 });
  let playhead = 0;
  let playing = true;
  let selectionReads = 0;
  const seq = {
    name: "S",
    getPlayerPosition: async () => ({ ticks: String(playing ? (playhead += 1000) : playhead) }),
    getSelection: async () => { selectionReads++; return { getTrackItems: async () => [] }; },
  };
  const ppro = { Project: { getActiveProject: () => ({ getActiveSequence: () => seq }) } };
  const ctl = createController({ render: () => {}, initialState: { sequence: null, transform: null } });
  const align = createAlignFeature({ ppro, ctl });
  const run = async (ms) => {
    for (let i = 0; i < ms / 150; i++) {
      t.mock.timers.tick(150);
      await new Promise((resolve) => setImmediate(resolve));
    }
  };
  align.startPolling();
  await run(150);  // first tick only records where the playhead is
  selectionReads = 0;
  for (let i = 0; i < 3; i++) { await align.poll(); await run(1000); }
  assert.equal(selectionReads, 0, `${selectionReads} full reads from the pointer while the playhead was moving`);
  playing = false;
  await run(300);  // one tick sees the last move, the next sees it still
  await align.poll();
  align.stopPolling();
  assert.ok(selectionReads >= 1, "the pointer did not read once the playhead stopped");
});
